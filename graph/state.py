from typing import Literal, Optional, TypedDict
from pydantic import BaseModel


class Assertion(BaseModel):
    request_id: str
    description: str            # e.g. "Status code is 200"
    script: str                 # pm.test(...) JavaScript
    source_rule: str            # which spec/business rule it came from
    confidence: float
    origin: Literal["drafted", "saved"] = "drafted"   # drafted by the LLM, or loaded from Postman
    status: Literal["proposed", "approved", "edited", "rejected"] = "proposed"
    reviewer_comment: Optional[str] = None


class Verdict(BaseModel):
    request_id: str
    assertion: str
    label: Literal["defect", "bad_assertion", "environment", "test_data", "inconclusive"]
    evidence: dict              # request, expected, actual, error
    qa_confirmed: Optional[bool] = None


class APIPilotState(TypedDict):
    mode: str                   # "draft" (LLM drafts new assertions) or "audit" (review saved ones)
    collection_uid: str
    workspace_id: str
    rules_path: str
    collection: dict            # raw Postman JSON
    requests: list[dict]        # parsed, redacted request context
    rules: dict                 # business rules YAML
    assertions: list[Assertion]
    working_copy_uid: str
    writeback_summary: dict
    run_results: dict           # Newman JSON report
    verdicts: list[Verdict]
    jira_issues: list[str]
