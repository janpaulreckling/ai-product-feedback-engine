import pytest

from src import generate_data, triage_agent


@pytest.fixture(scope="session")
def pipeline(tmp_path_factory):
    """Full mock pipeline in a temp dir so tests never touch the committed data/outputs."""
    root = tmp_path_factory.mktemp("run")
    data, out = root / "data", root / "output"
    generate_data.generate(data)
    triage_agent.run(data, out, mock=True)
    return {"data": data, "out": out, "root": root}
