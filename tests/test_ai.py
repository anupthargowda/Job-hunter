from scout import ai, outreach


def test_pick_model_prefers_current_flash(monkeypatch):
    class R:
        def raise_for_status(self): pass
        def json(self):
            g = ["generateContent"]
            return {"models": [
                {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": g},
                {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": g},
                {"name": "models/gemini-3.9-flash-preview", "supportedGenerationMethods": g},
                {"name": "models/gemini-3.8-flash-image", "supportedGenerationMethods": g},
                {"name": "models/text-embedding-5", "supportedGenerationMethods": ["embedContent"]}]}
    monkeypatch.setattr(ai, "_model_cache", None)
    monkeypatch.setattr(ai.requests, "get", lambda *a, **k: R())
    assert ai.pick_model("k") == "models/gemini-3.8-flash"


def test_no_key_means_template(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert ai.generate_json("x") is None


def test_fit_note_trims_to_300():
    long = "Hi Ravi, " + "I built AI products. " * 30
    assert len(outreach.fit_note(long)) <= 300
