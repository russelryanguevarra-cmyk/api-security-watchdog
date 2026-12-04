from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    kind: Literal["api", "domain", "dependencies"]
    url: HttpUrl | None = None
    expected_status: int = 200
    latency_warning_ms: int = 2000
    contract: str | None = None
    requirements: str | None = None


class TargetConfig(BaseModel):
    targets: list[Target]


class CheckResult(BaseModel):
    target: str
    check: str
    status: Literal["OK", "WARNING", "CRITICAL", "ERROR"]
    message: str
    latency_ms: float | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class GitHubRepository(BaseModel):
    full_name: str
    html_url: HttpUrl
    default_branch: str


class OpenMeteoForecast(BaseModel):
    latitude: float
    longitude: float
    current_weather: dict[str, Any]
