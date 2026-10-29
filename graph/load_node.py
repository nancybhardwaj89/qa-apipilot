import os
import requests
import yaml


def load_node(state):
    """Fetch the selected Postman collection and its source-of-truth rules file."""
    uid = state["collection_uid"]
    resp = requests.get(
        f"https://api.getpostman.com/collections/{uid}",
        headers={"X-Api-Key": os.getenv("POSTMAN_API_KEY")},
        timeout=30,
    )
    resp.raise_for_status()

    # The dashboard passes the rules file matched to this collection
    rules = {}
    rules_path = state.get("rules_path") or os.getenv("RULES_PATH")
    if rules_path:   # audit mode can run without a rules file
        with open(rules_path, encoding="utf-8") as f:
            rules = yaml.safe_load(f) or {}

    return {"collection": resp.json()["collection"], "rules": rules}
