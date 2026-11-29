import json
import sys
from pathlib import Path


def check_report(payload: object) -> None:
    if not isinstance(payload, dict) or not isinstance(payload.get("site"), list):
        raise ValueError("Missing ZAP site results")
    sites = payload["site"]
    if not sites:
        raise ValueError("ZAP did not scan any sites")
    for site in sites:
        if not isinstance(site, dict) or not isinstance(site.get("alerts"), list):
            raise ValueError("Invalid ZAP site results")
        for alert in site["alerts"]:
            if not isinstance(alert, dict) or "riskcode" not in alert:
                raise ValueError("Invalid ZAP alert")
            risk = int(alert["riskcode"])
            if not 0 <= risk <= 3:
                raise ValueError("Unknown ZAP risk level")
            if risk >= 2:
                raise ValueError(
                    f"Blocking ZAP finding: {alert.get('name', 'unnamed')} (risk {risk})"
                )


if __name__ == "__main__":
    check_report(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
    print("DAST gate passed: no medium or high findings")
