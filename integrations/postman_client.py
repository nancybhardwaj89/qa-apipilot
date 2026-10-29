import os, requests
from dotenv import load_dotenv
import yaml

load_dotenv()
KEY, UID = os.getenv("POSTMAN_API_KEY"), os.getenv("COLLECTION_UID")

resp = requests.get(f"https://api.getpostman.com/collections/{UID}",
                    headers={"X-Api-Key": KEY}, timeout=30)
resp.raise_for_status()
collection = resp.json()["collection"]

print("Collection:", collection["info"]["name"])
for item in collection["item"]:
    req = item["request"]
    url = req["url"]["raw"] if isinstance(req["url"], dict) else req["url"]
    print(f'{req["method"]:6} {item["name"]:20} {url}')
    
    import sys; sys.path.append(".")
from graph.parse_node import parse_node
import json
print(json.dumps(parse_node({"collection": collection})["requests"], indent=2))

from graph.generate_node import generate_node
rules = yaml.safe_load(open("rules/restful_booker_rules.yaml"))
reqs = parse_node({"collection": collection})["requests"]
out = generate_node({"requests": reqs, "rules": rules})
for a in out["assertions"]:
    print(f"\n[{a.confidence}] {a.description}  <- {a.source_rule}\n{a.script}")