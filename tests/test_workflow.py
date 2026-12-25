from __future__ import annotations

import json
from collections import deque

import httpx
import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from skill_eval import workflow
from skill_eval.contracts import Annotation, Job, Policy, Skill
from skill_eval.data import Taxonomy, read_jsonl
from skill_eval.workflow import PROMPT, Proposal, Settings, run_annotations


@pytest.fixture
def inputs():
    job = Job(
        jd_id="A",
        title="Analyst",
        company="Example",
        description="Required: Excel. Nice to have: SQL.",
    )
    taxonomy = Taxonomy(
        names={"microsoft excel": "Microsoft Excel", "sql": "SQL"},
        aliases={"excel": "Microsoft Excel"},
    )
    policy = Policy(
        version="test",
        synonyms={"Excel": "Microsoft Excel"},
        annotation_rules=["Use exact source excerpts."],
    )
    settings = Settings(
        provider="openai",
        model="fake",
        model_revision="fake-v1",
        workers=1,
        input_usd_per_million=1.0,
        output_usd_per_million=2.0,
    )
    return [job], taxonomy, policy, settings


def proposal(name="Excel", evidence="Required: Excel.", modality="required", ambiguities=None):
    return Proposal(
        skills=[Skill(skill=name, modality=modality, evidence=evidence)],
        ambiguities=ambiguities or [],
        abstention_reason=None,
    )


def fake_chain(*replies):
    calls = []
    pending = deque(replies)

    def invoke(values):
        prompt = PROMPT.invoke(values)
        assert all("model_tags" not in message.content for message in prompt.messages)
        calls.append(json.loads(values["input"]))
        reply = pending.popleft()
        if isinstance(reply, Exception):
            raise reply
        return {
            "parsed": reply,
            "raw": AIMessage(
                content="",
                usage_metadata={
                    "input_tokens": 20,
                    "output_tokens": 10,
                    "total_tokens": 30,
                },
            ),
            "parsing_error": ValueError("bad JSON") if reply is None else None,
        }

    return RunnableLambda(invoke), calls


def test_clean_candidate_cached_and_traced(inputs, tmp_path):
    chain, calls = fake_chain(proposal())
    output, workdir = tmp_path / "annotations.jsonl", tmp_path / "state"
    assert run_annotations(*inputs, workdir, output, chain=chain) == {"candidate": 1}
    row = read_jsonl(output, Annotation)[0]
    assert row.skills[0].skill == "Microsoft Excel"
    assert row.origin.model_revision == inputs[3].model_revision
    assert row.origin.reconsidered is False
    assert "reconsider" not in calls[0]
    first = output.read_bytes()
    assert run_annotations(*inputs, workdir, output, chain=chain) == {"candidate": 1}
    assert len(calls) == 1
    assert first == output.read_bytes()
    line = json.loads((workdir / "calls.jsonl").read_text())
    assert line["total_tokens"] == 30
    assert line["estimated_cost_usd"] == pytest.approx(0.00004)
    assert "Required: Excel" not in json.dumps(line)


def test_cached_graph_needs_no_provider_and_honors_source_change(inputs, tmp_path, monkeypatch):
    jobs, taxonomy, policy, settings = inputs
    output = tmp_path / "annotations.jsonl"
    state = tmp_path / "state"
    chain, calls = fake_chain(proposal(), proposal())
    run_annotations(*inputs, state, output, chain=chain)
    monkeypatch.setattr(workflow, "build_chain", lambda _: pytest.fail("unexpected provider setup"))
    assert run_annotations(*inputs, state, output) == {"candidate": 1}
    revised = [jobs[0].model_copy(update={"description": jobs[0].description + " New role."})]
    run_annotations(revised, taxonomy, policy, settings, state, output, chain=chain)
    assert len(calls) == 2


def test_provider_retry_exhaustion_and_anonymous_trace(inputs, tmp_path, monkeypatch):
    delays = []
    monkeypatch.setattr(workflow.time, "sleep", delays.append)
    chain, calls = fake_chain(*[TimeoutError("secret response") for _ in range(3)])
    state = tmp_path / "state"
    output = tmp_path / "annotations.jsonl"
    assert run_annotations(*inputs, state, output, chain=chain) == {"failed": 1}
    assert len(calls) == 3 and len(delays) == 2 and delays[1] > delays[0]
    assert "secret response" not in (state / "calls.jsonl").read_text()
    assert read_jsonl(output, Annotation)[0].issues == ["request_timeout"]


def test_persistent_bad_schema_and_unsupported_context_are_never_published(inputs, tmp_path):
    jobs, taxonomy, policy, settings = inputs
    jobs = [jobs[0].model_copy(update={"description": "Our team uses SQL. Required: Excel."})]
    wrong = proposal()
    wrong.skills.append(Skill(skill="SQL", modality="required", evidence="Our team uses SQL."))
    chain, calls = fake_chain(None, wrong)
    output = tmp_path / "out.jsonl"
    assert run_annotations(
        jobs, taxonomy, policy, settings, tmp_path / "state", output, chain=chain
    ) == {"review": 1}
    assert len(calls) == 2 and "role context" in read_jsonl(output, Annotation)[0].issues[0]


def test_excessive_rate_limit_wait_is_terminal(inputs, tmp_path, monkeypatch):
    request = httpx.Request("POST", "https://example.invalid")
    response = httpx.Response(429, request=request, headers={"Retry-After": "600"})
    chain, calls = fake_chain(
        httpx.HTTPStatusError("slow down", request=request, response=response)
    )
    monkeypatch.setattr(workflow.time, "sleep", lambda _: pytest.fail("excessive wait"))
    output = tmp_path / "out.jsonl"
    assert run_annotations(*inputs, tmp_path / "state", output, chain=chain) == {"failed": 1}
    assert len(calls) == 1
    assert "exceeds_budget" in read_jsonl(output, Annotation)[0].issues[0]


@pytest.mark.parametrize(
    "bad_output",
    [
        None,
        proposal(name="PostgreSQL"),
        proposal(evidence="Required: Python."),
        proposal(name="SQL", evidence="Nice to have: SQL."),
        proposal(ambiguities=["Requirements unclear"]),
    ],
)
def test_reconsideration_repairs_schema_evidence_taxonomy_and_modality(
    inputs, tmp_path, bad_output
):
    chain, calls = fake_chain(bad_output, proposal())
    output = tmp_path / "records.jsonl"
    assert run_annotations(*inputs, tmp_path / "state", output, chain=chain) == {"candidate": 1}
    assert len(calls) == 2
    assert calls[1]["reconsider"]["issues"]
    assert read_jsonl(output, Annotation)[0].origin.reconsidered is True


def test_unresolved_semantic_claim_routes_to_human(inputs, tmp_path):
    unsupported = proposal(name="SQL", evidence="Required: Excel.")
    chain, calls = fake_chain(unsupported, proposal())
    output = tmp_path / "records.jsonl"
    assert run_annotations(*inputs, tmp_path / "state", output, chain=chain) == {"review": 1}
    row = read_jsonl(output, Annotation)[0]
    assert "human confirmation: SQL" in row.issues[0]
    assert len(calls) == 2


def test_omitted_named_requirement_routes_to_review(inputs, tmp_path):
    jobs, taxonomy, policy, settings = inputs
    jobs = [jobs[0].model_copy(update={"description": "Required: Excel and SQL."})]
    partial = proposal(evidence="Required: Excel and SQL.")
    chain, calls = fake_chain(partial, partial)
    output = tmp_path / "annotations.jsonl"
    assert run_annotations(
        jobs, taxonomy, policy, settings, tmp_path / "state", output, chain=chain
    ) == {"review": 1}
    assert "Explicit requirement missing from proposal: SQL" in calls[1]["reconsider"]["issues"]
    assert read_jsonl(output, Annotation)[0].issues == calls[1]["reconsider"]["issues"]


def test_rate_limit_retry_is_bounded_and_recoverable(inputs, tmp_path, monkeypatch):
    request = httpx.Request("POST", "https://example.invalid")
    error = httpx.HTTPStatusError(
        "429",
        request=request,
        response=httpx.Response(429, request=request, headers={"Retry-After": "2"}),
    )
    delays = []
    monkeypatch.setattr(workflow.time, "sleep", delays.append)
    chain, _ = fake_chain(error, proposal())
    output, state = tmp_path / "output.jsonl", tmp_path / "state"
    assert run_annotations(*inputs, state, output, chain=chain) == {"candidate": 1}
    assert delays == [2.0]
    events = [json.loads(line) for line in (state / "calls.jsonl").read_text().splitlines()]
    assert [event["outcome"] for event in events] == ["rate_limited", "received"]
    assert events[0]["total_tokens"] is None


def test_failures_resume_only_on_request(inputs, tmp_path):
    jobs, taxonomy, policy, settings = inputs
    settings = settings.model_copy(update={"attempts": 1})
    output, state = tmp_path / "output.jsonl", tmp_path / "state"
    chain, calls = fake_chain(TimeoutError(), proposal())
    assert run_annotations(jobs, taxonomy, policy, settings, state, output, chain=chain) == {
        "failed": 1
    }
    assert read_jsonl(output, Annotation)[0].issues == ["request_timeout"]
    assert run_annotations(jobs, taxonomy, policy, settings, state, output, chain=chain) == {
        "failed": 1
    }
    assert len(calls) == 1
    assert run_annotations(
        jobs, taxonomy, policy, settings, state, output, chain=chain, retry_failed=True
    ) == {"candidate": 1}
    assert len(calls) == 2


def test_interrupted_reconsideration_resumes_from_checkpoint(inputs, tmp_path):
    workdir, output = tmp_path / "state", tmp_path / "annotations.jsonl"
    broken_chain, broken_calls = fake_chain(None, RuntimeError("simulated interruption"))
    with pytest.raises(RuntimeError, match="simulated interruption"):
        run_annotations(*inputs, workdir, output, chain=broken_chain)
    assert len(broken_calls) == 2
    assert not output.exists()
    chain, calls = fake_chain(proposal())
    assert run_annotations(*inputs, workdir, output, chain=chain) == {"candidate": 1}
    assert len(calls) == 1 and "reconsider" in calls[0]


def test_changed_model_revision_invalidates_cache(inputs, tmp_path):
    jobs, taxonomy, policy, settings = inputs
    workdir, output = tmp_path / "state", tmp_path / "annotations.jsonl"
    chain, calls = fake_chain(proposal(), proposal())
    run_annotations(*inputs, workdir, output, chain=chain)
    first = read_jsonl(output, Annotation)[0].origin.thread_id
    settings = settings.model_copy(update={"model_revision": "fake-v2"})
    run_annotations(jobs, taxonomy, policy, settings, workdir, output, chain=chain)
    second = read_jsonl(output, Annotation)[0].origin.thread_id
    assert first != second and len(calls) == 2


def test_openai_adapter_round_trip_with_mock_transport(inputs, tmp_path, monkeypatch):
    jobs, taxonomy, policy, settings = inputs
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        requests.append(payload)
        assert request.url.path.endswith("/chat/completions")
        assert "model_tags" not in json.dumps(payload["messages"])
        assert "Required: Excel." in json.dumps(payload["messages"])
        assert payload["tools"][0]["function"]["name"] == "Proposal"
        return httpx.Response(
            200,
            json={
                "id": "test-completion",
                "object": "chat.completion",
                "created": 0,
                "model": "test-model",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "tool_calls",
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "test-call",
                                    "type": "function",
                                    "function": {
                                        "name": "Proposal",
                                        "arguments": proposal().model_dump_json(),
                                    },
                                }
                            ],
                        },
                    }
                ],
                "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
            },
        )

    real_factory = workflow.init_chat_model
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:

        def factory(*args, **kwargs):
            return real_factory(*args, **kwargs, http_client=client, api_key="unit-test-key")

        monkeypatch.setattr(workflow, "init_chat_model", factory)
        output = tmp_path / "annotations.jsonl"
        assert run_annotations(jobs, taxonomy, policy, settings, tmp_path / "state", output) == {
            "candidate": 1,
        }
    assert len(requests) == 1
    assert read_jsonl(output, Annotation)[0].skills[0].skill == "Microsoft Excel"
