"""Configuration and the only commands the speaker may execute."""
import ipaddress
import json
import re
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9.% ]", " ", text.lower())).strip()


def local_url(url: str) -> str:
    parsed = urlsplit(url)
    _ = parsed.port  # Reject malformed port numbers during configuration, before any I/O.
    if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password:
        raise ValueError("Use an HTTP(S) local endpoint without credentials in its URL")
    host = parsed.hostname
    if host != "localhost":
        try:
            addr = ipaddress.ip_address(host or "")
        except ValueError as exc:
            raise ValueError("Use localhost or an explicit LAN IP, not a public hostname") from exc
        private = any(addr in net for net in (
            ipaddress.ip_network("10.0.0.0/8"), ipaddress.ip_network("172.16.0.0/12"),
            ipaddress.ip_network("192.168.0.0/16"), ipaddress.ip_network("fc00::/7"),
        ) if addr.version == net.version)
        if not (addr.is_loopback or private):
            raise ValueError("Speech, model, and home-control endpoints must stay local")
    if parsed.query or parsed.fragment:
        raise ValueError("Endpoint URLs must not include queries or fragments")
    return url.rstrip("/")


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Action(StrictModel):
    target: str = Field(min_length=1, max_length=80)
    operation: Literal["on", "off", "brightness", "temperature", "status"]
    value: float | None = Field(default=None, strict=True, allow_inf_nan=False)

    @model_validator(mode="after")
    def check_value(self):
        numeric = self.operation in {"brightness", "temperature"}
        if numeric != (self.value is not None):
            raise ValueError("Brightness/temperature require a value; other operations do not")
        return self


class Plan(StrictModel):
    actions: list[Action] = Field(min_length=1, max_length=8)


class Device(StrictModel):
    name: str
    aliases: list[str] = Field(min_length=1)
    domain: Literal["light", "fan", "climate"]
    entity_id: str
    minimum_temperature: float = 16
    maximum_temperature: float = 30

    @model_validator(mode="after")
    def check_entity(self):
        if not re.fullmatch(self.domain + r"\.[a-z0-9_]+", self.entity_id):
            raise ValueError("Entity ID must match the configured device domain")
        if self.minimum_temperature >= self.maximum_temperature:
            raise ValueError("Invalid temperature limits")
        return self


class SensorBinding(StrictModel):
    entity_id: str = Field(pattern=r"^(sensor|binary_sensor)\.[a-z0-9_]+$")
    room: str = Field(pattern=r"^[a-z0-9_]+$")
    sensor_type: str = Field(pattern=r"^[a-z0-9_]+$")
    unit: str
    active_value: str | None = None
    inactive_value: str = "clear"
    above: float | None = Field(default=None,allow_inf_nan=False)
    below: float | None = Field(default=None,allow_inf_nan=False)


class Settings(StrictModel):
    mode: Literal["demo", "home_assistant"] = "demo"
    wake_phrase: str = "hey jemm"
    devices: dict[str, Device]
    scenes: dict[str, list[Action]] = Field(default_factory=dict)
    sensors: list[SensorBinding] = Field(default_factory=list)
    asr_url: str = "http://127.0.0.1:8081"
    tts_url: str = "http://127.0.0.1:5000"
    home_assistant_url: str = "http://127.0.0.1:8123"
    ollama_url: str = "http://127.0.0.1:11434"
    planner_model: str | None = None
    confirmation_seconds: float = Field(default=3, ge=0.05, le=10)
    state_path: str = "~/.home-brain/speaker/state.sqlite3"

    @field_validator("planner_model")
    @classmethod
    def local_model_only(cls, value):
        if value and re.search(r"(^|[:/\-])cloud($|[:/\-])",value.lower()):
            raise ValueError("The speaker planner requires locally installed weights, not an Ollama cloud route")
        return value

    _endpoints = field_validator("asr_url", "tts_url", "home_assistant_url", "ollama_url")(local_url)

    @model_validator(mode="after")
    def check_registry(self):
        aliases = {}
        for target, device in self.devices.items():
            for alias in [target, device.name, *device.aliases]:
                key = normalize(alias)
                if key in aliases and aliases[key] != target:
                    raise ValueError(f"Ambiguous device alias: {alias}")
                aliases[key] = target
        for actions in self.scenes.values():
            self.validate_plan(Plan(actions=actions))
        return self

    def resolve(self, alias: str) -> str:
        key = normalize(alias)
        for target, device in self.devices.items():
            if key in {normalize(x) for x in [target, device.name, *device.aliases]}:
                return target
        raise ValueError("Unknown device; use a configured device name")

    def validate_plan(self, plan: Plan) -> Plan:
        seen = set()
        for action in plan.actions:
            if action.target not in self.devices:
                raise ValueError("Plan references a device outside the configured registry")
            device = self.devices[action.target]
            if action.target in seen:
                raise ValueError("Use at most one action per device in a command")
            seen.add(action.target)
            if action.operation == "brightness":
                if device.domain != "light" or not 0 <= action.value <= 100:
                    raise ValueError("Brightness requires a light and a value from 0 to 100")
            if action.operation == "temperature":
                if device.domain != "climate" or not device.minimum_temperature <= action.value <= device.maximum_temperature:
                    raise ValueError("Temperature is outside the configured Celsius limits")
        return plan


def load_settings(path: str | Path | None = None) -> Settings:
    path = Path(path) if path else Path(__file__).with_name("config.example.json")
    return Settings.model_validate(json.loads(path.read_text()))
