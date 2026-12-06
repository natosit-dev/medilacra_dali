"""Real Matchbox to HAPI JPA/PostgreSQL; requires fresh dedicated receiver."""
import os
import pytest
from dali_fhir.corpus import run_corpus
from dali_fhir.hapi_lab import persist_corpus
from dali_fhir.hapi import DEFAULT_HAPI
from transformation.matchbox import DEFAULT_BASE

pytestmark=pytest.mark.skipif(os.getenv("DALI_HAPI_LIVE")!="1",reason="requires dedicated empty local HAPI and Matchbox")
BASE=os.getenv("DALI_HAPI_BASE",DEFAULT_HAPI)
MATCHBOX=os.getenv("DALI_MATCHBOX_BASE",DEFAULT_BASE)

def test_receiving_corpus(tmp_path):
    root=tmp_path/"d6"
    corpus=run_corpus(root,MATCHBOX)
    assert corpus["passed"],corpus
    r=persist_corpus(root,corpus["corpus_run_id"],BASE,MATCHBOX)
    assert r["passed"],r
    assert r["totals"]=={"stored_cases":30,"blocked_cases":2,"resource_instances":462,"unique_resources":404,"readback_fhir_assertions":3599}
    assert r["repeat"]["passed"] and r["strict"]["passed"]
    assert r["final_recheck"]["passed"]
