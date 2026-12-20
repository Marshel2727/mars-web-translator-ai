import asyncio
from unittest.mock import AsyncMock, patch
import pytest
from app.services.cache_service import TranslationCacheService
from app.services.translator_service import TranslatorService
from app.schemas.translate import OllamaOptionsPayload, TranslateItem


@pytest.mark.asyncio
async def test_cache_service_crud():
    cache = TranslationCacheService()
    
    # Verify initial stats
    stats = await cache.get_stats()
    assert stats["total_entries"] == 0
    
    # Set entry
    await cache.set("Hello", "translate", "Halo")
    
    # Get entry
    val = await cache.get("Hello", "translate")
    assert val == "Halo"
    
    # Case and whitespace are semantic and must not collide.
    assert await cache.get("hello", "translate") is None
    assert await cache.get("  Hello  ", "translate") is None

    # Only line endings are normalized.
    await cache.set("Line 1\r\nLine 2", "translate", "Baris")
    assert await cache.get("Line 1\nLine 2", "translate") == "Baris"
    
    # Miss check
    val_miss = await cache.get("Goodbye", "translate")
    assert val_miss is None
    
    # Update stats
    stats = await cache.get_stats()
    assert stats["total_entries"] == 2
    assert stats["schema_version"] == 2
    
    # Clear cache
    await cache.clear()
    stats = await cache.get_stats()
    assert stats["total_entries"] == 0


@pytest.mark.asyncio
async def test_translator_service_cache_hit(mock_ollama_client):
    service = TranslatorService()
    cache = TranslationCacheService()
    await cache.set(
        "Open the door",
        "translate",
        "Buka pintu",
        service.translation_profile(),
    )
    
    result = await service.translate("Open the door", "translate")
    
    assert result == "Buka pintu"
    mock_ollama_client.generate.assert_not_called()


@pytest.mark.asyncio
async def test_translator_service_cache_miss(mock_ollama_client):
    mock_ollama_client.generate.return_value = "Buka jendela"
    
    service = TranslatorService()
    result = await service.translate("Open the window", "translate")
    
    assert result == "Buka jendela"
    mock_ollama_client.generate.assert_called_once()
    
    # Verify it was saved to cache with correct model
    cache = TranslationCacheService()
    cached = await cache.get(
        "Open the window", "translate", service.translation_profile()
    )
    assert cached == "Buka jendela"


@pytest.mark.asyncio
async def test_translator_service_skip_indonesian(mock_ollama_client):
    service = TranslatorService()
    indonesian_text = "Saya sedang belajar bahasa Indonesia dengan bantuan komputer ini."
    result = await service.translate(indonesian_text, "translate")
    
    assert result == indonesian_text
    mock_ollama_client.generate.assert_not_called()


@pytest.mark.asyncio
async def test_translator_service_sanitize_rules(mock_ollama_client):
    mock_ollama_client.generate.return_value = "<text_to_translate>Halo Dunia</text_to_translate> Aturan: Jangan ubah kode."
    
    service = TranslatorService()
    result = await service.translate("Hello World 1", "translate")
    assert result == "Hello World 1"  # _sanitize returns None for leak → translate returns original
    
    mock_ollama_client.generate.return_value = "<text_to_translate>Halo Dunia</text_to_translate>"
    result = await service.translate("Hello World 2", "translate")
    assert result == "Halo Dunia"


@pytest.mark.asyncio
async def test_batch_translate_success(mock_ollama_client):
    # Mock numbered list batch return (new format)
    mock_ollama_client.generate.return_value = "[1] Satu\n[2] Dua"
    
    service = TranslatorService()
    items = [
        TranslateItem(id="1", text="One"),
        TranslateItem(id="2", text="Two")
    ]
    results = await service.translate_batch(items, "translate")
    
    assert results == {"1": "Satu", "2": "Dua"}
    
    # Verify both stored in cache with correct model
    cache = TranslationCacheService()
    profile = service.translation_profile()
    assert await cache.get("One", "translate", profile) == "Satu"
    assert await cache.get("Two", "translate", profile) == "Dua"


@pytest.mark.asyncio
async def test_batch_translate_fallback_on_invalid_output(mock_ollama_client):
    """When model output has no numbered list, falls back to individual translation."""
    mock_ollama_client.generate.side_effect = [
        "some random text without numbered format",  # Batch call
        "Satu",                                      # Individual fallback 1
        "Dua",                                       # Individual fallback 2
    ]
    
    service = TranslatorService()
    items = [
        TranslateItem(id="1", text="One"),
        TranslateItem(id="2", text="Two")
    ]
    results = await service.translate_batch(items, "translate")
    
    assert results == {"1": "Satu", "2": "Dua"}


@pytest.mark.asyncio
async def test_batch_translate_fallback_on_missing_item(mock_ollama_client):
    """When model returns fewer items than expected, missing ones fall back individually."""
    mock_ollama_client.generate.side_effect = [
        "[1] Satu",  # Batch call returns only 1 of 2 items
        "Dua",        # Individual fallback for item 2
    ]
    
    service = TranslatorService()
    items = [
        TranslateItem(id="1", text="One"),
        TranslateItem(id="2", text="Two")
    ]
    results = await service.translate_batch(items, "translate")
    
    assert results == {"1": "Satu", "2": "Dua"}


@pytest.mark.asyncio
async def test_batch_does_not_retry_unchanged_result(mock_ollama_client):
    mock_ollama_client.generate.return_value = "[1] API"

    service = TranslatorService()
    results = await service.translate_batch(
        [TranslateItem(id="api", text="API")],
        "translate",
    )

    assert results == {"api": "API"}
    assert mock_ollama_client.generate.await_count == 1


def test_batch_parser_preserves_multiline_output():
    service = TranslatorService()
    parsed = service._parse_batch_result(
        "[1] Baris pertama\nBaris kedua\n\n[2] Hasil lain",
        expected_count=2,
    )

    assert parsed == {
        0: "Baris pertama\nBaris kedua",
        1: "Hasil lain",
    }


@pytest.mark.asyncio
async def test_translator_service_applies_glossary(mock_ollama_client):
    mock_ollama_client.generate.return_value = "Pengakuan perangkat keras"

    service = TranslatorService()
    result = await service.translate("Hardware support feature", "translate")

    assert result == "Dukungan perangkat keras"


def test_api_health_endpoint(test_client):
    from app.services.model_service import get_active_model

    active = get_active_model()
    with (
        patch(
            "app.api.v1.endpoints.health.list_installed_models",
            new=AsyncMock(return_value=[active]),
        ),
        patch("app.api.v1.endpoints.health.OllamaClient") as client_class,
    ):
        client_class.return_value.is_model_on_gpu = AsyncMock(return_value=True)
        response = test_client.get("/api/v1/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["active_model"]["gpu"] is True
    assert len(data["translation_profile"]) == 64


def test_api_cache_endpoints(test_client):
    response = test_client.delete("/api/v1/cache/clear")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    
    response = test_client.get("/api/v1/cache/stats")
    assert response.status_code == 200
    assert response.json()["total_entries"] == 0


def test_api_batch_translate_endpoint(test_client, mock_ollama_client):
    mock_ollama_client.generate.return_value = "[1] Terjemahan Sukses"
    
    payload = {
        "mode": "translate",
        "items": [
            {"id": "abc", "text": "Successful translation"}
        ]
    }
    response = test_client.post("/api/v1/translate/batch", json=payload)
    assert response.status_code == 200
    
    res_data = response.json()
    assert len(res_data["results"]) == 1
    assert res_data["results"][0]["id"] == "abc"
    assert res_data["results"][0]["translated_text"] == "Terjemahan Sukses"
    assert len(res_data["translation_profile"]) == 64


# ================================================================
# Tests for OllamaOptionsPayload
# ================================================================

def test_ollama_options_payload_defaults():
    opts = OllamaOptionsPayload()
    assert opts.num_ctx is None
    assert opts.num_predict is None
    assert opts.temperature is None
    assert opts.top_p is None
    assert opts.keep_alive is None


def test_ollama_options_payload_subtitle_preset():
    opts = OllamaOptionsPayload(
        num_ctx=512,
        num_predict=64,
        temperature=0.0,
        top_p=0.8,
        keep_alive="30m",
    )
    assert opts.num_ctx == 512
    assert opts.num_predict == 64
    assert opts.keep_alive == "30m"


@pytest.mark.asyncio
async def test_translator_service_passes_options_to_ollama(mock_ollama_client):
    mock_ollama_client.generate.return_value = "Terjemahan opsi"

    opts = OllamaOptionsPayload(num_ctx=512, num_predict=64, temperature=0.0, top_p=0.8, keep_alive="15m")
    service = TranslatorService()
    result = await service.translate("Options forward test", "translate", options=opts)

    assert result == "Terjemahan opsi"
    call_kwargs = mock_ollama_client.generate.call_args
    assert call_kwargs is not None
    passed_options = call_kwargs.kwargs.get("options") or {}
    assert passed_options.get("num_ctx") == 512
    assert passed_options.get("num_predict") == 64
    assert call_kwargs.kwargs.get("keep_alive") == "15m"


def test_api_batch_translate_with_ollama_options(test_client, mock_ollama_client):
    mock_ollama_client.generate.return_value = "[1] Terjemahan dengan opsi"

    payload = {
        "mode": "translate",
        "items": [{"id": "x1", "text": "Options test in API"}],
        "options": {
            "num_ctx": 512,
            "num_predict": 64,
            "temperature": 0.0,
            "top_p": 0.8,
            "keep_alive": "30m",
        },
    }
    response = test_client.post("/api/v1/translate/batch", json=payload)
    assert response.status_code == 200
    res_data = response.json()
    assert res_data["results"][0]["translated_text"] == "Terjemahan dengan opsi"


@pytest.mark.asyncio
async def test_batch_translate_deduplicates_identical_items(mock_ollama_client):
    mock_ollama_client.generate.return_value = "[1] Buka pintu\n[2] Buka pintu sekarang"

    service = TranslatorService()
    items = [
        TranslateItem(id="a", text="Open the door"),
        TranslateItem(id="b", text="Open the door"),
        TranslateItem(id="c", text="Open the door\r\nnow"),
        TranslateItem(id="d", text="Open the door\nnow"),
    ]
    results = await service.translate_batch(items, "translate")

    assert results == {
        "a": "Buka pintu",
        "b": "Buka pintu",
        "c": "Buka pintu sekarang",
        "d": "Buka pintu sekarang",
    }
    mock_ollama_client.generate.assert_awaited_once()
    sent_prompt = mock_ollama_client.generate.call_args.args[0]
    assert '<item index="1">Open the door</item>' in sent_prompt
    assert '<item index="2">' in sent_prompt
    assert '<item index="3">' not in sent_prompt

    stats = await TranslationCacheService().get_stats()
    assert stats["total_entries"] == 2


@pytest.mark.asyncio
async def test_batch_translate_deduplicates_on_individual_fallback(mock_ollama_client):
    mock_ollama_client.generate.side_effect = [
        "unstructured output",
        "Buka pintu",
        "Tutup jendela",
    ]

    service = TranslatorService()
    items = [
        TranslateItem(id="a", text="Open the door"),
        TranslateItem(id="b", text="Open the door"),
        TranslateItem(id="c", text="Close the window"),
        TranslateItem(id="d", text="Close the window"),
    ]
    results = await service.translate_batch(items, "translate")

    assert results == {
        "a": "Buka pintu",
        "b": "Buka pintu",
        "c": "Tutup jendela",
        "d": "Tutup jendela",
    }
    assert mock_ollama_client.generate.await_count == 3


@pytest.mark.asyncio
async def test_batch_translate_deduplicates_missing_item_fallback(mock_ollama_client):
    mock_ollama_client.generate.side_effect = [
        "[1] Satu",
        "Dua",
    ]

    service = TranslatorService()
    items = [
        TranslateItem(id="1", text="One"),
        TranslateItem(id="2", text="One"),
        TranslateItem(id="3", text="Two"),
        TranslateItem(id="4", text="Two"),
    ]
    results = await service.translate_batch(items, "translate")

    assert results == {"1": "Satu", "2": "Satu", "3": "Dua", "4": "Dua"}
    assert mock_ollama_client.generate.await_count == 2


@pytest.mark.asyncio
async def test_batch_translate_uses_cache_get_batch_single_query(mock_ollama_client):
    mock_ollama_client.generate.return_value = "[1] Tutup jendela"

    service = TranslatorService()
    profile = service.translation_profile()
    await service.cache.set("Open the door", "translate", "Buka pintu", profile)

    with (
        patch.object(service.cache, "get_batch", wraps=service.cache.get_batch) as get_batch_spy,
        patch.object(service.cache, "get", wraps=service.cache.get) as get_spy,
    ):
        results = await service.translate_batch(
            [
                TranslateItem(id="1", text="Open the door"),
                TranslateItem(id="2", text="Open the door"),
                TranslateItem(id="3", text="Close the window"),
            ],
            "translate",
        )

    assert results == {
        "1": "Buka pintu",
        "2": "Buka pintu",
        "3": "Tutup jendela",
    }
    get_batch_spy.assert_awaited_once_with(
        ["Open the door", "Open the door", "Close the window"],
        "translate",
        profile,
    )
    get_spy.assert_not_awaited()
    mock_ollama_client.generate.assert_awaited_once()
    sent_prompt = mock_ollama_client.generate.call_args.args[0]
    assert '<item index="1">Close the window</item>' in sent_prompt
    assert '<item index="2">' not in sent_prompt


@pytest.mark.asyncio
async def test_batch_translate_falls_back_when_get_batch_raises(mock_ollama_client):
    mock_ollama_client.generate.return_value = "[1] Tutup jendela"

    service = TranslatorService()
    profile = service.translation_profile()
    await service.cache.set("Open the door", "translate", "Buka pintu", profile)

    with patch.object(
        service.cache, "get_batch", new=AsyncMock(side_effect=RuntimeError("db busy"))
    ):
        results = await service.translate_batch(
            [
                TranslateItem(id="1", text="Open the door"),
                TranslateItem(id="2", text="Close the window"),
            ],
            "translate",
        )

    assert results == {"1": "Buka pintu", "2": "Tutup jendela"}


@pytest.mark.asyncio
async def test_translator_service_unescapes_xml_entities_and_preserves_tokens(mock_ollama_client):
    mock_ollama_client.generate.return_value = "Gunakan &lt;code&gt; &amp; &gt; di sini"

    service = TranslatorService()
    result = await service.translate("Use <code> & > here", "translate")
    assert result == "Gunakan <code> & > di sini"

    mock_ollama_client.generate.return_value = "Jalankan perintah dan baca panduan"
    rejected = await service.translate(
        "Run {{CODE_0}} and read https://example.com/docs", "translate"
    )
    assert rejected == "Run {{CODE_0}} and read https://example.com/docs"


@pytest.mark.asyncio
async def test_subtitle_mode_translates_contextually_and_skips_indonesian(mock_ollama_client):
    mock_ollama_client.generate.return_value = "[1] Kita mulai servernya\n[2] lalu buka browsernya"

    service = TranslatorService()
    items = [
        TranslateItem(id="sub-1", text="Let's start the server"),
        TranslateItem(id="sub-2", text="then open the browser"),
        TranslateItem(id="sub-3", text="Sekarang kita lihat hasilnya di halaman ini"),
    ]
    results = await service.translate_batch(items, "subtitle")

    assert results == {
        "sub-1": "Kita mulai servernya",
        "sub-2": "lalu buka browsernya",
        "sub-3": "Sekarang kita lihat hasilnya di halaman ini",
    }
    sent_prompt = mock_ollama_client.generate.call_args.args[0]
    assert "subtitle video berurutan" in sent_prompt
    assert '<item index="3">' not in sent_prompt


def test_api_batch_translate_accepts_subtitle_mode(test_client, mock_ollama_client):
    mock_ollama_client.generate.return_value = "[1] Halo semua"

    payload = {
        "mode": "subtitle",
        "items": [{"id": "s1", "text": "Hello everyone"}],
    }
    response = test_client.post("/api/v1/translate/batch", json=payload)
    assert response.status_code == 200
    assert response.json()["results"][0]["translated_text"] == "Halo semua"


def test_batch_parser_single_item_without_prefix_and_out_of_range():
    service = TranslatorService()
    assert service._parse_batch_result("Tampilkan lebih banyak", expected_count=1) == {
        0: "Tampilkan lebih banyak"
    }
    with pytest.raises(ValueError):
        service._parse_batch_result("[2] Di luar batas", expected_count=1)


@pytest.mark.asyncio
async def test_batch_translate_single_item_without_prefix_and_strips_item_tag(mock_ollama_client):
    mock_ollama_client.generate.return_value = "Tampilkan lebih banyak</item>"

    service = TranslatorService()
    results = await service.translate_batch(
        [TranslateItem(id="1", text="Show more")],
        "translate",
    )

    assert results == {"1": "Tampilkan lebih banyak"}
    mock_ollama_client.generate.assert_awaited_once()


@pytest.mark.asyncio
async def test_batch_explain_single_item_uses_5_point_build_explain_prompt(mock_ollama_client):
    five_point_response = (
        "1. Maksud utama: Mengelola state lokal di komponen.\n"
        "2. Penjelasan sederhana: Hook ini menyimpan nilai yang bisa berubah.\n"
        "3. Istilah penting: useState, state.\n"
        "4. Contoh pemahaman: const [count, setCount] = useState(0).\n"
        "5. Kesimpulan singkat: Gunakan untuk data dinamis komponen."
    )
    mock_ollama_client.generate.return_value = five_point_response

    service = TranslatorService()
    results = await service.translate_batch(
        [TranslateItem(id="exp-1", text="React useState hook manages local state")],
        "explain",
    )

    assert results == {"exp-1": five_point_response}
    mock_ollama_client.generate.assert_awaited_once()
    sent_prompt = mock_ollama_client.generate.call_args.args[0]
    assert "<text_to_explain>" in sent_prompt
    assert "1. Maksud utama" in sent_prompt
    assert "5. Kesimpulan singkat" in sent_prompt
    assert '<item index="1">' not in sent_prompt

    cached = await TranslationCacheService().get(
        "React useState hook manages local state",
        "explain",
        service.translation_profile(),
    )
    assert cached == five_point_response


@pytest.mark.asyncio
async def test_batch_explain_multi_item_requests_5_point_structure(mock_ollama_client):
    mock_ollama_client.generate.return_value = (
        "[1] 1. Maksud utama: Mengatur state.\n"
        "2. Penjelasan sederhana: Menyimpan nilai komponen.\n"
        "3. Istilah penting: state.\n"
        "4. Contoh pemahaman: Penghitung klik.\n"
        "5. Kesimpulan singkat: Untuk data internal.\n"
        "[2] 1. Maksud utama: Menjalankan efek samping.\n"
        "2. Penjelasan sederhana: Berjalan setelah render.\n"
        "3. Istilah penting: effect.\n"
        "4. Contoh pemahaman: Fetch API.\n"
        "5. Kesimpulan singkat: Untuk sinkronisasi eksternal."
    )

    service = TranslatorService()
    results = await service.translate_batch(
        [
            TranslateItem(id="e1", text="React state"),
            TranslateItem(id="e2", text="React effect"),
        ],
        "explain",
    )

    assert "1. Maksud utama: Mengatur state." in results["e1"]
    assert "5. Kesimpulan singkat: Untuk data internal." in results["e1"]
    assert "1. Maksud utama: Menjalankan efek samping." in results["e2"]
    sent_prompt = mock_ollama_client.generate.call_args.args[0]
    assert '<item index="1">React state</item>' in sent_prompt
    assert '<item index="2">React effect</item>' in sent_prompt
    for point in (
        "1. Maksud utama",
        "2. Penjelasan sederhana",
        "3. Istilah penting",
        "4. Contoh pemahaman",
        "5. Kesimpulan singkat",
    ):
        assert point in sent_prompt


@pytest.mark.asyncio
async def test_batch_fallback_masks_inline_code_without_collision(mock_ollama_client):
    mock_ollama_client.generate.side_effect = [
        "[1] Objek `Future` yang menjalankan {{CODE_0}}.",
        "Objek {{CODE_1}} yang menjalankan {{CODE_0}}.",
    ]

    service = TranslatorService()
    source = "A `Future-like` object that runs {{CODE_0}}."
    results = await service.translate_batch(
        [TranslateItem(id="fb-1", text=source)],
        "translate",
    )

    expected = "Objek `Future-like` yang menjalankan {{CODE_0}}."
    assert results == {"fb-1": expected}
    assert mock_ollama_client.generate.await_count == 2
    fallback_prompt = mock_ollama_client.generate.call_args_list[1].args[0]
    assert "A {{CODE_1}} object that runs {{CODE_0}}." in fallback_prompt
    assert "`Future-like`" not in fallback_prompt

    cached = await TranslationCacheService().get(
        source, "translate", service.translation_profile()
    )
    assert cached == expected


@pytest.mark.asyncio
async def test_batch_explain_does_not_mask_inline_code(mock_ollama_client):
    explanation = (
        "1. Maksud utama: Membuat objek `Future-like`.\n"
        "2. Penjelasan sederhana: Menunggu proses asinkron.\n"
        "3. Istilah penting: `Future-like`.\n"
        "4. Contoh pemahaman: Seperti janji nilai di masa depan.\n"
        "5. Kesimpulan singkat: Dasar eksekusi asinkron."
    )
    mock_ollama_client.generate.return_value = explanation

    service = TranslatorService()
    results = await service.translate_batch(
        [TranslateItem(id="exp-code", text="Explain `Future-like` object")],
        "explain",
    )

    assert results == {"exp-code": explanation}
    sent_prompt = mock_ollama_client.generate.call_args.args[0]
    assert "Explain `Future-like` object" in sent_prompt


@pytest.mark.asyncio
async def test_translate_retries_with_inline_code_masking_on_missing_token(mock_ollama_client):
    mock_ollama_client.generate.side_effect = [
        "Objek `Future` yang menjalankan korutin Python.",
        "Objek {{CODE_0}} yang menjalankan coroutine Python.",
    ]

    service = TranslatorService()
    source = "A `Future-like` object that runs a Python coroutine."
    result = await service.translate(source, "translate")

    expected = "Objek `Future-like` yang menjalankan coroutine Python."
    assert result == expected
    assert mock_ollama_client.generate.await_count == 2
    retry_prompt = mock_ollama_client.generate.call_args_list[1].args[0]
    assert "A {{CODE_0}} object that runs a Python coroutine." in retry_prompt

    cached = await TranslationCacheService().get(
        source, "translate", service.translation_profile()
    )
    assert cached == expected


@pytest.mark.asyncio
async def test_translate_batch_stream_yields_wave1_before_micro_batches(mock_ollama_client):
    service = TranslatorService()
    profile = service.translation_profile()
    await service.cache.set("Cached line", "translate", "Baris cache", profile)

    mock_ollama_client.generate.side_effect = [
        "[1] Satu\n[2] Dua",
        "[1] Tiga",
    ]

    items = [
        TranslateItem(id="skip-1", text="Ini adalah kalimat bahasa Indonesia yang cukup panjang."),
        TranslateItem(id="cache-1", text="Cached line"),
        TranslateItem(id="u1", text="First item"),
        TranslateItem(id="u2", text="Second item"),
        TranslateItem(id="u2-dup", text="Second item"),
        TranslateItem(id="u3", text="Third item"),
    ]

    stream = service.translate_batch_stream(items, "translate", micro_batch_size=2)

    wave1 = await anext(stream)
    assert wave1 == [
        ("skip-1", "Ini adalah kalimat bahasa Indonesia yang cukup panjang.", False),
        ("cache-1", "Baris cache", True),
    ]
    assert mock_ollama_client.generate.await_count == 0

    wave2 = await anext(stream)
    assert wave2 == [
        ("u1", "Satu", False),
        ("u2", "Dua", False),
        ("u2-dup", "Dua", False),
    ]
    assert mock_ollama_client.generate.await_count == 1

    wave3 = await anext(stream)
    assert wave3 == [("u3", "Tiga", False)]
    assert mock_ollama_client.generate.await_count == 2

    with pytest.raises(StopAsyncIteration):
        await anext(stream)


@pytest.mark.asyncio
async def test_translate_batch_stream_respects_micro_batch_and_max_chars(mock_ollama_client):
    mock_ollama_client.generate.side_effect = [
        "[1] Hasil 1",
        "[1] Hasil 2",
        "[1] Hasil 3",
        "[1] Hasil 4",
    ]
    service = TranslatorService()
    items = [
        TranslateItem(id="1", text="First sentence!"),
        TranslateItem(id="2", text="Second sentence"),
        TranslateItem(id="3", text="Third sentence!"),
        TranslateItem(id="4", text="Fourth sentence"),
    ]

    with patch("app.services.translator_service.settings.MAX_BATCH_CHARS", 20):
        waves = [
            wave
            async for wave in service.translate_batch_stream(
                items, "translate", micro_batch_size=3
            )
        ]

    assert len(waves) == 4
    assert mock_ollama_client.generate.await_count == 4


@pytest.mark.asyncio
async def test_translate_batch_stream_fallback_on_parse_error_and_missing_item(mock_ollama_client):
    mock_ollama_client.generate.side_effect = [
        "unstructured output",
        "Satu",
        "Dua",
        "[1] Tiga",
        "Empat",
    ]
    service = TranslatorService()
    items = [
        TranslateItem(id="1", text="One"),
        TranslateItem(id="2", text="Two"),
        TranslateItem(id="3", text="Three"),
        TranslateItem(id="4", text="Four"),
    ]

    waves = [
        wave
        async for wave in service.translate_batch_stream(
            items, "translate", micro_batch_size=2
        )
    ]

    assert waves == [
        [("1", "Satu", False), ("2", "Dua", False)],
        [("3", "Tiga", False)],
        [("4", "Empat", False)],
    ]


@pytest.mark.asyncio
async def test_translate_batch_stream_propagates_cancellation(mock_ollama_client):
    started = asyncio.Event()

    async def slow_generate(*args, **kwargs):
        started.set()
        await asyncio.sleep(10)
        return "[1] Tidak tercapai"

    mock_ollama_client.generate.side_effect = slow_generate
    service = TranslatorService()

    async def consume():
        async for _ in service.translate_batch_stream(
            [TranslateItem(id="1", text="Cancel test")],
            "translate",
            micro_batch_size=1,
        ):
            pass

    task = asyncio.create_task(consume())
    await started.wait()
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.asyncio
async def test_translate_batch_stream_explain_single_item_chunk(mock_ollama_client):
    five_point_1 = (
        "1. Maksud utama: Mengelola state.\n"
        "2. Penjelasan sederhana: Menyimpan nilai.\n"
        "3. Istilah penting: state.\n"
        "4. Contoh pemahaman: Counter.\n"
        "5. Kesimpulan singkat: Data lokal."
    )
    five_point_2 = (
        "1. Maksud utama: Menjalankan efek.\n"
        "2. Penjelasan sederhana: Setelah render.\n"
        "3. Istilah penting: effect.\n"
        "4. Contoh pemahaman: Fetch.\n"
        "5. Kesimpulan singkat: Sinkronisasi."
    )
    mock_ollama_client.generate.side_effect = [five_point_1, five_point_2]

    service = TranslatorService()
    waves = [
        wave
        async for wave in service.translate_batch_stream(
            [
                TranslateItem(id="e1", text="React state"),
                TranslateItem(id="e2", text="React effect"),
            ],
            "explain",
            micro_batch_size=1,
        )
    ]

    assert waves == [
        [("e1", five_point_1, False)],
        [("e2", five_point_2, False)],
    ]
    assert "<text_to_explain>" in mock_ollama_client.generate.call_args_list[0].args[0]


def test_chunk_items_places_oversized_single_item_in_own_chunk():
    service = TranslatorService()
    items = [
        TranslateItem(id="1", text="short"),
        TranslateItem(id="2", text="this item is longer than twenty chars"),
        TranslateItem(id="3", text="end"),
    ]
    chunks = service._chunk_items(items, max_chars=20)
    assert [[i.id for i in c] for c in chunks] == [["1"], ["2"], ["3"]]


@pytest.mark.asyncio
async def test_batch_translate_caches_completed_chunk_before_later_chunk_fails(mock_ollama_client):
    from app.clients.ollama_client import OllamaTimeoutError

    mock_ollama_client.generate.side_effect = [
        "[1] Kalimat satu",
        OllamaTimeoutError("timeout on chunk 2"),
    ]
    service = TranslatorService()
    items = [
        TranslateItem(id="1", text="Sentence one here"),
        TranslateItem(id="2", text="Sentence two here"),
    ]

    with patch("app.services.translator_service.settings.MAX_BATCH_CHARS", 20):
        with pytest.raises(OllamaTimeoutError):
            await service.translate_batch(items, "translate")

    cached = await TranslationCacheService().get(
        "Sentence one here", "translate", service.translation_profile()
    )
    assert cached == "Kalimat satu"


@pytest.mark.asyncio
async def test_individual_fallback_batches_cache_writes_in_single_set_batch(mock_ollama_client):
    mock_ollama_client.generate.side_effect = [
        "unstructured output",
        "Satu",
        "Dua",
    ]
    service = TranslatorService()
    with (
        patch.object(service.cache, "set_batch", wraps=service.cache.set_batch) as set_batch_spy,
        patch.object(service.cache, "set", wraps=service.cache.set) as set_spy,
    ):
        results = await service.translate_batch(
            [
                TranslateItem(id="1", text="One"),
                TranslateItem(id="2", text="Two"),
            ],
            "translate",
        )

    assert results == {"1": "Satu", "2": "Dua"}
    set_batch_spy.assert_awaited_once()
    set_spy.assert_not_awaited()
