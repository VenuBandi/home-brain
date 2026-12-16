"""Fast local grammar, with an optional local Ollama planner for other phrasing."""
import re

import httpx

from speaker.schema import Action, Plan, Settings, normalize


def parse_command(text: str, config: Settings) -> Plan | None:
    text = normalize(text)
    wake = normalize(config.wake_phrase)
    if text.startswith(wake + " "):
        text = text[len(wake):].strip()
    text = re.sub(r"^(please )", "", text)
    text = re.sub(r" please$", "", text)
    for scene, actions in config.scenes.items():
        name = normalize(scene)
        if text in {name, f"activate {name}", f"start {name}", f"set {name}"}:
            return config.validate_plan(Plan(actions=actions))
    match = re.fullmatch(r"(?:turn|switch) (on|off) (?:the )?(.+)", text)
    if match:
        return config.validate_plan(Plan(actions=[Action(target=config.resolve(match[2]), operation=match[1])]))
    match = re.fullmatch(r"(?:turn|switch) (?:the )?(.+?) (on|off)", text)
    if match:
        return config.validate_plan(Plan(actions=[Action(target=config.resolve(match[1]), operation=match[2])]))
    match = re.fullmatch(r"(?:dim|set) (?:the )?(.+?) to (\d+(?:\.\d+)?)\s*(?:%|percent)", text)
    if match:
        return config.validate_plan(Plan(actions=[Action(target=config.resolve(match[1]), operation="brightness", value=float(match[2]))]))
    match = re.fullmatch(r"set (?:the )?(.+?) to (\d+(?:\.\d+)?)(?: degrees)?(?: c| celsius)?", text)
    if match:
        return config.validate_plan(Plan(actions=[Action(target=config.resolve(match[1]), operation="temperature", value=float(match[2]))]))
    match = re.fullmatch(r"(?:status of|what is the status of|check) (?:the )?(.+)", text)
    if match:
        return Plan(actions=[Action(target=config.resolve(match[1]), operation="status")])
    return None


async def plan_command(text: str, config: Settings, client: httpx.AsyncClient) -> tuple[Plan, bool]:
    plan = parse_command(text, config)
    if plan:
        return plan, False
    if not config.planner_model:
        raise ValueError("Try a configured scene, turn on/off a named device, dim a light, or set a thermostat in Celsius")
    registry = {key: {"name": value.name, "aliases": value.aliases, "domain": value.domain}
                for key, value in config.devices.items()}
    response = await client.post(config.ollama_url + "/api/chat", json={
        "model": config.planner_model, "stream": False,
        "format": Plan.model_json_schema(), "options": {"temperature": 0, "num_predict": 180},
        "messages": [{"role": "system", "content": (
            "Convert a home command into the supplied JSON schema. Only use these registered "
            "targets and on/off/brightness/temperature/status operations. Temperatures are Celsius. "
            "Do not invent targets or infer actions from questions. Registry: " + str(registry))},
            {"role": "user", "content": text}],
    })
    response.raise_for_status()
    return config.validate_plan(Plan.model_validate_json(response.json()["message"]["content"])), True
