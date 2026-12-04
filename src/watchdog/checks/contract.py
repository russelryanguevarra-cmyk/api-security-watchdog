from pydantic import ValidationError

from watchdog.models import CheckResult, GitHubRepository, OpenMeteoForecast, Target

CONTRACTS = {"github_repository": GitHubRepository, "open_meteo": OpenMeteoForecast}


def check_contract(target: Target, response) -> CheckResult:
    if response is None or not target.contract:
        return CheckResult(
            target=target.name,
            check="contract",
            status="ERROR",
            message="No response or contract configured",
        )
    model = CONTRACTS.get(target.contract)
    if model is None:
        return CheckResult(
            target=target.name, check="contract", status="ERROR", message="Unknown contract"
        )
    try:
        model.model_validate(response.json())
    except (ValidationError, ValueError) as exc:
        return CheckResult(
            target=target.name,
            check="contract",
            status="CRITICAL",
            message=f"JSON contract failed: {type(exc).__name__}",
        )
    return CheckResult(
        target=target.name, check="contract", status="OK", message="JSON contract matched"
    )
