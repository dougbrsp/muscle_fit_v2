"""Fala do Modo Treino (#626): preferencia, rota de fala, cache no S3 e tetos. ElevenLabs e S3 simulados, sem rede."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import elevenlabs_client as el
from app import exercise_card_storage as storage
from app import workout_speech as ws
from app import workout_speech_core as core
from app.security import Identity, get_current_identity
from tests.support.fake_s3 import FakeS3, FakeS3Error, FakeS3NoSuchKey
from tests.support.workout_speech_fake import PreferenceDB

pytestmark = pytest.mark.usefixtures("permissoes_por_papel")

ALUNO, OUTRO = 2, 3
BUCKET = "bucket-teste"
NOTE = "Boa série. **Mantenha** a carga na próxima."


_S3 = FakeS3


@pytest.fixture
def env(monkeypatch):
    db = PreferenceDB({ALUNO: 1, OUTRO: 1})
    s3 = _S3()
    jobs = {
        "job-serie": {"owner": ALUNO, "job_type": "workout-ai-evaluate-set", "status": "done", "result": {"note": NOTE}},
        "job-resumo": {"owner": ALUNO, "job_type": "workout-ai-exercise-summary", "status": "done",
                       "result": {"summary": "Resumo do exercício."}},
        "job-outro": {"owner": OUTRO, "job_type": "workout-ai-evaluate-set", "status": "done", "result": {"note": "x"}},
        "job-pendente": {"owner": ALUNO, "job_type": "workout-ai-evaluate-set", "status": "pending"},
        "job-insights": {"owner": ALUNO, "job_type": "insights", "status": "done", "result": {"note": "x"}},
        "job-vazio": {"owner": ALUNO, "job_type": "workout-ai-evaluate-set", "status": "done", "result": {"note": "  "}},
    }

    def get_job(job_id, now=None, *, owner_user_id):
        job = jobs.get(job_id)
        if job is None or job["owner"] != owner_user_id:
            return None
        return {k: v for k, v in job.items() if k != "owner"}

    calls: list[str] = []

    def synth(text, *, voice_id, model_id, output_format, deadline):
        calls.append(text)
        assert (voice_id, model_id, output_format) == (core.VOICE_ID, core.MODEL_ID, core.OUTPUT_FORMAT)
        return b"ID3-mp3"

    monkeypatch.setattr(ws, "transaction", db.transaction)
    monkeypatch.setattr(ws.async_jobs, "get_job", get_job)
    monkeypatch.setattr(ws, "_s3_client", lambda: s3)
    monkeypatch.setattr(storage, "presign_client", lambda: s3)
    monkeypatch.setenv("EQUIPMENT_PHOTOS_BUCKET", BUCKET)
    monkeypatch.setenv("WORKOUT_SPEECH_PREFIX", "workout-speech/")
    monkeypatch.setenv(el.API_KEY_ENV, "chave-falsa")
    monkeypatch.setattr(el, "synthesize", synth)
    monkeypatch.setattr(ws, "budget", core.DailyCharBudget())
    return db, s3, calls


def _client(role="regular", user_id=ALUNO):
    app = FastAPI()
    app.include_router(ws.router)
    app.dependency_overrides[get_current_identity] = lambda: Identity(user_id=user_id, role=role, source="session")
    return TestClient(app, raise_server_exceptions=False)


def _speech(job_id, **kw):
    return _client(**kw).post("/workout-mode/speech", json={"job_id": job_id})


# --- dono -----------------------------------------------------------------------------------------------------------


def test_normalizacao_e_chave_do_cache_estaveis():
    assert core.normalize_text("  **Boa**\n\nsérie  ") == "Boa série"
    chave = core.cache_key("Boa série")
    assert chave.startswith("workout-speech/") and chave.endswith(".mp3")
    assert chave == core.cache_key(core.normalize_text("Boa   _série_"))
    assert chave != core.cache_key("Boa série!")


def test_teto_diario_por_usuario_e_global_e_virada_do_dia():
    agora = [0.0]
    b = core.DailyCharBudget(clock=lambda: agora[0])
    assert b.reserve(1, core.USER_DAILY_CHARS) is None
    assert b.reserve(1, 1) == core.REASON_USER_DAILY_LIMIT
    b.release(1, 10)
    assert b.reserve(1, 10) is None
    for uid in range(2, 2 + core.GLOBAL_DAILY_CHARS // core.USER_DAILY_CHARS):
        b.reserve(uid, core.USER_DAILY_CHARS)
    assert b.reserve(999, 1) == core.REASON_GLOBAL_DAILY_LIMIT
    agora[0] += 86400
    assert b.reserve(1, 1) is None


# --- rota de fala ---------------------------------------------------------------------------------------------------


def test_cache_miss_sintetiza_grava_e_devolve_url(env):
    _db, s3, calls = env
    r = _speech("job-serie")
    corpo = r.json()
    assert r.status_code == 200 and corpo["status"] == "ready" and corpo["expires_in"] == core.SPEECH_URL_EXPIRES_SECONDS
    chave = core.cache_key(core.normalize_text(NOTE))
    assert calls == [core.normalize_text(NOTE)]
    assert s3.objects[(BUCKET, chave)].content_type == "audio/mpeg"
    assert chave in corpo["url"]


def test_cache_hit_nao_chama_elevenlabs(env):
    _db, s3, calls = env
    assert _speech("job-resumo").json()["status"] == "ready"
    assert _speech("job-resumo").json()["status"] == "ready"
    assert len(calls) == 1


def test_head_403_e_storage_error_sem_chamar_elevenlabs(env, monkeypatch):
    _db, s3, calls = env

    def head(**kw):
        raise FakeS3NoSuchKey("negado", code="403")

    monkeypatch.setattr(s3, "head_object", head)
    assert _speech("job-serie").json() == {"status": "unavailable", "reason": core.REASON_STORAGE_ERROR}
    assert calls == [] and ws.budget._total == 0


def test_head_404_conta_como_miss(env, monkeypatch):
    _db, s3, calls = env

    def head(**kw):
        raise FakeS3NoSuchKey("nao existe", code="404")

    monkeypatch.setattr(s3, "head_object", head)
    assert _speech("job-serie").json()["status"] == "ready" and len(calls) == 1


def test_put_falho_mantem_creditos_gastos_e_loga_sem_texto(env, monkeypatch):
    _db, s3, _calls = env
    s3.fail_put_keys.add(core.cache_key(core.normalize_text(NOTE)))
    eventos = []
    monkeypatch.setattr(ws, "log_event", lambda *a, **kw: eventos.append((a, kw)))
    assert _speech("job-serie").json() == {"status": "unavailable", "reason": core.REASON_STORAGE_ERROR}
    assert ws.budget._total == len(core.normalize_text(NOTE))
    assert eventos and "Mantenha" not in repr(eventos) and "http" not in repr(eventos)


def test_preferencia_desligada_nao_le_job_nem_chama(env):
    db, _s3, calls = env
    db.enabled[ALUNO] = 0
    assert _speech("job-serie").json() == {"status": "disabled"}
    assert _speech("inexistente").json() == {"status": "disabled"}
    assert calls == []


def test_job_de_outro_usuario_ou_inexistente_404(env):
    assert _speech("job-outro").status_code == 404
    assert _speech("nao-existe").status_code == 404


def test_job_pendente_409_e_tipo_errado_422(env):
    assert _speech("job-pendente").status_code == 409
    assert _speech("job-insights").status_code == 422


def test_corpo_com_texto_do_cliente_422(env):
    r = _client().post("/workout-mode/speech", json={"job_id": "job-serie", "text": "fale isto"})
    assert r.status_code == 422


def test_texto_vazio_unavailable_sem_chamada(env):
    _db, _s3, calls = env
    assert _speech("job-vazio").json() == {"status": "unavailable", "reason": core.REASON_EMPTY_TEXT}
    assert calls == []


def test_chave_ausente_unavailable(env, monkeypatch):
    monkeypatch.delenv(el.API_KEY_ENV)
    _db, _s3, calls = env
    assert _speech("job-serie").json() == {"status": "unavailable", "reason": core.REASON_NOT_CONFIGURED}
    assert calls == []


def test_teto_estourado_unavailable_sem_chamada(env, monkeypatch):
    _db, _s3, calls = env
    monkeypatch.setattr(core, "USER_DAILY_CHARS", 5)
    assert _speech("job-serie").json() == {"status": "unavailable", "reason": core.REASON_USER_DAILY_LIMIT}
    assert calls == []


def test_erro_do_provedor_unavailable_e_devolve_reserva(env, monkeypatch):
    def falha(text, **kw):
        raise el.ElevenLabsError(el.KIND_QUOTA, 402)

    monkeypatch.setattr(el, "synthesize", falha)
    assert _speech("job-serie").json() == {"status": "unavailable", "reason": core.REASON_PROVIDER_ERROR}
    assert ws.budget._total == 0


@pytest.mark.parametrize(
    ("kind", "devolve", "motivo"),
    [
        (el.KIND_INVALID_KEY, True, core.REASON_PROVIDER_ERROR),
        (el.KIND_RATE_LIMIT, True, core.REASON_PROVIDER_ERROR),
        (el.KIND_CONNECTION, True, core.REASON_PROVIDER_ERROR),
        (el.KIND_TIMEOUT, True, core.REASON_TIMEOUT),
        (el.KIND_TIMEOUT_BODY, False, core.REASON_TIMEOUT),
        (el.KIND_FAILURE, False, core.REASON_PROVIDER_ERROR),
        (el.KIND_BAD_RESPONSE, False, core.REASON_PROVIDER_ERROR),
    ],
)
def test_reserva_so_volta_sem_cobranca(env, monkeypatch, kind, devolve, motivo):
    monkeypatch.setattr(el, "synthesize", lambda text, **kw: (_ for _ in ()).throw(el.ElevenLabsError(kind)))
    assert _speech("job-serie").json() == {"status": "unavailable", "reason": motivo}
    assert ws.budget._total == (0 if devolve else len(core.normalize_text(NOTE)))


def _relogio(monkeypatch, *instantes):
    """Relogio simulado: devolve os instantes em ordem e repete o ultimo."""
    fila = list(instantes)
    monkeypatch.setattr(ws, "_now", lambda: fila.pop(0) if len(fila) > 1 else fila[0])


def test_deadline_unico_chega_a_sintese(env, monkeypatch):
    _relogio(monkeypatch, 100.0)
    prazos = []
    monkeypatch.setattr(el, "synthesize", lambda text, **kw: prazos.append(kw["deadline"]) or b"ID3")
    assert _speech("job-serie").json()["status"] == "ready"
    assert prazos == [100.0 + core.REQUEST_BUDGET_SECONDS]


def test_orcamento_esgotado_antes_da_sintese_timeout_sem_reserva(env, monkeypatch):
    _db, _s3, calls = env
    _relogio(monkeypatch, 0.0, core.REQUEST_BUDGET_SECONDS + 1)
    r = _speech("job-serie")
    assert r.status_code == 200 and r.json() == {"status": "unavailable", "reason": core.REASON_TIMEOUT}
    assert calls == [] and ws.budget._total == 0


def test_dedup_espera_so_o_restante_do_orcamento(env, monkeypatch):
    _db, _s3, calls = env
    chave = core.cache_key(core.normalize_text(NOTE))
    esperas = []

    class Evento:
        def wait(self, segundos):
            esperas.append(segundos)
            return False

    monkeypatch.setitem(ws._inflight, chave, Evento())
    _relogio(monkeypatch, 0.0, 0.0, 0.0, core.REQUEST_BUDGET_SECONDS - 2)
    assert _speech("job-serie").json() == {"status": "unavailable", "reason": core.REASON_TIMEOUT}
    assert esperas == [2.0] and calls == []


def test_dona_reconfere_cache_antes_de_reservar(env, monkeypatch):
    _db, s3, calls = env
    chave = core.cache_key(core.normalize_text(NOTE))
    heads = []
    original = s3.head_object

    def head(**kw):
        heads.append(1)
        if len(heads) == 1:  # outra dona gravou entre o primeiro head e a reserva
            s3.put_object(Bucket=BUCKET, Key=chave, Body=b"ID3", ContentType="audio/mpeg")
            raise FakeS3NoSuchKey("nao existe", code="404")
        return original(**kw)

    monkeypatch.setattr(s3, "head_object", head)
    assert _speech("job-serie").json()["status"] == "ready"
    assert calls == [] and ws.budget._total == 0 and len(heads) == 2


def test_sintese_concorrente_mesma_chave_chama_uma_vez(env):
    import threading

    _db, _s3, calls = env
    saidas = []
    ts = [threading.Thread(target=lambda: saidas.append(_speech("job-serie").json()["status"])) for _ in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert saidas == ["ready", "ready"] and len(calls) == 1


def test_falha_no_s3_ou_no_job_nunca_5xx(env, monkeypatch):
    _db, s3, _calls = env
    s3.fail_put_keys.add(core.cache_key(core.normalize_text(NOTE)))
    r = _speech("job-serie")
    assert r.status_code == 200 and r.json()["status"] == "unavailable"

    def explode(*a, **kw):
        raise FakeS3Error("dynamo fora")

    monkeypatch.setattr(ws.async_jobs, "get_job", explode)
    r = _speech("job-resumo")
    assert r.status_code == 200 and r.json()["status"] == "unavailable"


# --- preferencia ----------------------------------------------------------------------------------------------------


def test_get_e_put_da_preferencia(env):
    db, _s3, _calls = env
    db.enabled[ALUNO] = 0
    c = _client()
    assert c.get("/me/workout-speech").json() == {"enabled": False}
    assert c.put("/me/workout-speech", json={"enabled": True}).json() == {"enabled": True}
    assert db.enabled[ALUNO] == 1 and c.get("/me/workout-speech").json() == {"enabled": True}
    assert c.put("/me/workout-speech", json={"enabled": "sim"}).status_code == 422
    assert c.put("/me/workout-speech", json={"enabled": True, "user_id": 3}).status_code == 422
    assert db.enabled[OUTRO] == 1


def test_preferencia_antes_da_migracao(env, monkeypatch):
    db = PreferenceDB(missing_column=True)
    monkeypatch.setattr(ws, "transaction", db.transaction)
    c = _client()
    assert c.get("/me/workout-speech").json() == {"enabled": False}
    assert c.put("/me/workout-speech", json={"enabled": True}).status_code == 503
    assert _speech("job-serie").json() == {"status": "disabled"}


def test_sem_permissao_403(env):
    r = _client(role="sem_permissao").get("/me/workout-speech")
    assert r.status_code in (401, 403)


def test_prazo_estourado_depois_das_leituras_nao_sintetiza(env, monkeypatch):
    _db, _s3, calls = env
    _relogio(monkeypatch, 0.0, core.REQUEST_BUDGET_SECONDS + 1)
    assert _speech("job-serie").json() == {"status": "unavailable", "reason": core.REASON_TIMEOUT}
    assert calls == []


def test_prazo_estourado_antes_do_put_timeout_sem_liberar_reserva(env, monkeypatch):
    _db, s3, calls = env
    estouro = core.REQUEST_BUDGET_SECONDS + 1
    # inicio, leituras, 2 folgas (heads), pre-sintese, antes do put -> estoura
    _relogio(monkeypatch, 0.0, 1.0, 1.0, 1.0, 1.0, estouro)
    assert _speech("job-serie").json() == {"status": "unavailable", "reason": core.REASON_TIMEOUT}
    assert len(calls) == 1 and ws.budget._total == len(core.normalize_text(NOTE)) and not s3.objects


def test_prazo_estourado_antes_do_presign_timeout(env, monkeypatch):
    _relogio(monkeypatch, *([0.0] * 4), core.REQUEST_BUDGET_SECONDS + 1)
    assert _speech("job-serie").json() == {"status": "unavailable", "reason": core.REASON_TIMEOUT}


def test_cliente_s3_da_fala_tem_timeout_curto(monkeypatch):
    import boto3

    visto = {}
    monkeypatch.setattr(ws, "_s3_cache", None)
    monkeypatch.setattr(boto3, "client", lambda *a, **kw: visto.update(kw) or object())
    ws._s3_client()
    cfg = visto["config"]
    assert (cfg.connect_timeout, cfg.read_timeout, cfg.retries["total_max_attempts"]) == (2, 4, 1)
    monkeypatch.setattr(ws, "_s3_cache", None)


def test_sem_folga_s3_antes_do_segundo_head_timeout(env, monkeypatch):
    _db, _s3, calls = env
    chave = core.cache_key(core.normalize_text(NOTE))
    monkeypatch.setitem(ws._inflight, chave, type("E", (), {"wait": lambda self, s: True})())
    folga = core.S3_CONNECT_TIMEOUT_SECONDS + core.S3_READ_TIMEOUT_SECONDS
    _relogio(monkeypatch, 0.0, 1.0, 1.0, 1.0, core.REQUEST_BUDGET_SECONDS - folga + 0.5)
    assert _speech("job-serie").json() == {"status": "unavailable", "reason": core.REASON_TIMEOUT}
    assert calls == []


def test_folga_exata_permite_o_put(env, monkeypatch):
    _db, s3, _calls = env
    folga = core.S3_CONNECT_TIMEOUT_SECONDS + core.S3_READ_TIMEOUT_SECONDS
    _relogio(monkeypatch, 0.0, 1.0, 1.0, 1.0, 1.0, core.REQUEST_BUDGET_SECONDS - folga, 1.0)
    assert _speech("job-serie").json()["status"] == "ready" and s3.objects


def _sem_folga(monkeypatch, *antes):
    """Relogio com folga nas primeiras leituras e sem folga na checagem seguinte."""
    folga = core.S3_CONNECT_TIMEOUT_SECONDS + core.S3_READ_TIMEOUT_SECONDS
    _relogio(monkeypatch, *antes, core.REQUEST_BUDGET_SECONDS - folga + 0.5)
    heads, sints = [], []
    monkeypatch.setattr(ws, "_exists", lambda *a: heads.append(a) or False)
    monkeypatch.setattr(el, "synthesize", lambda text, **kw: sints.append(text) or b"ID3")
    return heads, sints


def test_sem_folga_s3_antes_do_primeiro_head_timeout(env, monkeypatch):
    heads, sints = _sem_folga(monkeypatch, 0.0, 1.0)
    assert _speech("job-serie").json() == {"status": "unavailable", "reason": core.REASON_TIMEOUT}
    assert heads == [] and sints == [] and ws.budget._total == 0


def test_sem_folga_s3_antes_do_head_da_dona_timeout_sem_reserva(env, monkeypatch):
    heads, sints = _sem_folga(monkeypatch, 0.0, 1.0, 1.0)
    assert _speech("job-serie").json() == {"status": "unavailable", "reason": core.REASON_TIMEOUT}
    assert len(heads) == 1 and sints == [] and ws.budget._total == 0 and ws._inflight == {}
