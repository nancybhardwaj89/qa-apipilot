import os
import json
import yaml
from pydantic import BaseModel
from langchain_groq import ChatGroq
from graph.state import Assertion


class AssertionDraft(BaseModel):
    description: str
    script: str
    source_rule: str
    confidence: float


class AssertionSet(BaseModel):
    assertions: list[AssertionDraft]


llm = ChatGroq(model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"), temperature=0)
generator = llm.with_structured_output(AssertionSet, method="json_schema").with_retry(
    stop_after_attempt=3
)

PROMPT = """You are a senior API QA engineer writing Postman test assertions.

REQUEST:
{request}

RULES FOR THIS REQUEST (source of truth):
{rules}

GLOBAL RULES:
{global_rules}

Write Postman assertions for this request, following these rules strictly:
1. Each assertion is ONE pm.test(...) block in valid Postman JavaScript.
2. Every assertion must cite the exact rule it checks in source_rule. Do not invent rules.
3. Only assert on THIS request's actual response. Skip rules about other scenarios
   (e.g. invalid credentials, missing auth, non-existent ids) - they need separate requests.
4. Never write conditional tests that cannot fail (no "if field exists then check").
5. Never assert on the request itself (pm.request), only on pm.response.
6. Use these exact styles:
   - Status:        pm.response.to.have.status(200);
   - Response time: pm.expect(pm.response.responseTime).to.be.below(2000);
   - Content-Type:  pm.expect(pm.response.headers.get("Content-Type")).to.match(/application\\/json/);
7. confidence: 0.9-1.0 only for direct, literal rule checks; 0.5-0.7 if you interpreted the rule.
8. Never include credentials or tokens in scripts.
9. When checking response against the request, always use JSON.parse(pm.request.body.raw) - never hardcode values

Return ONLY the JSON object matching the schema, no markdown or code fences."""


def generate_node(state):
    rules = state["rules"]
    all_assertions = []

    for req in state["requests"]:
        req_rules = rules["requests"].get(req["name"])
        if not req_rules:
            continue  # no source of truth -> no assertions

        result = generator.invoke(
            PROMPT.format(
                request=json.dumps(req, indent=2),
                rules=yaml.dump(req_rules),
                global_rules=yaml.dump(rules["global"]),
            )
        )

        for d in result.assertions:
            data = d.model_dump()
            data["script"] = data["script"].replace("\\n", "\n").strip()
            all_assertions.append(Assertion(request_id=req["id"], **data))

    return {"assertions": all_assertions}