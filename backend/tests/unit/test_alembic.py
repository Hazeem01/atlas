"""Alembic configuration and Stage 2 revision-chain tests."""

import importlib.util
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND_ROOT = Path(__file__).resolve().parents[2]

STAGE1_REVISION = "0001_stage1_baseline"
STAGE2_REVISION = "0002_stage2_research_foundation"
STAGE3_REVISION = "0003_evidence_database_checks"
STAGE4_REVISION = "0004_issuer_identity"
STAGE5_REVISION = "0005_source_documents"


def test_alembic_config_loads() -> None:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    assert config.get_main_option("script_location") == "alembic"


def test_revision_chain_is_linear() -> None:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    heads = script.get_heads()
    assert heads == [STAGE5_REVISION]
    assert script.get_current_head() == STAGE5_REVISION

    revisions = {rev.revision: rev.down_revision for rev in script.walk_revisions()}
    assert STAGE1_REVISION in revisions
    assert revisions[STAGE2_REVISION] == STAGE1_REVISION
    assert revisions[STAGE3_REVISION] == STAGE2_REVISION
    assert revisions[STAGE4_REVISION] == STAGE3_REVISION
    assert revisions[STAGE5_REVISION] == STAGE4_REVISION
    assert revisions[STAGE1_REVISION] is None


def test_baseline_migration_is_noop() -> None:
    """Stage 1 must remain a no-op baseline in migration history."""
    path = BACKEND_ROOT / "alembic" / "versions" / "0001_stage1_baseline.py"
    spec = importlib.util.spec_from_file_location("stage1_baseline", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.upgrade()
    module.downgrade()
