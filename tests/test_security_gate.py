import pytest

from scripts.check_zap import check_report


def test_accepts_low_risk_and_empty_alerts() -> None:
    check_report({"site": [{"alerts": [{"riskcode": "1", "name": "Informational"}]}]})
    check_report({"site": [{"alerts": []}]})


@pytest.mark.parametrize(
    "report",
    [
        {},
        {"site": []},
        {"site": [{}]},
        {"site": [{"alerts": [{}]}]},
        {"site": [{"alerts": [{"riskcode": "2", "name": "Medium"}]}]},
        {"site": [{"alerts": [{"riskcode": "3", "name": "High"}]}]},
        {"site": [{"alerts": [{"riskcode": "4"}]}]},
        {"site": [{"alerts": [{"riskcode": "unknown"}]}]},
    ],
)
def test_blocks_findings_and_incomplete_reports(report: object) -> None:
    with pytest.raises(ValueError):
        check_report(report)
