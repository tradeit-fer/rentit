import pytest
from src.services.exceptions import ModerationError
from src.services.moderation_service import ModerationService
from src.schemas.moderation import ModerationResponse
import httpx

def test_determine_status_approved():
   service = ModerationService()

   result = ModerationResponse(
      text_appropriate=True,
      image_appropriate=True,
      category_match=True,
      status="approved",
      reason="Listing is appropriate."
   )

   assert service.determine_status(result) == "approved"

@pytest.mark.parametrize(
   "text_ok, image_ok, category_ok, status, expected",
   [
        (True, True, True, "approved", "approved"),
        (False, True, True, "rejected", "review_required"),
        (True, False, True, "rejected", "review_required"),
        (True, True, False, "rejected", "review_required"),
        (True, True, True, "uncertain", "review_required"),
        (False, True, True, "approved", "review_required"),
        (True, True, True, "rejected", "review_required"),
    ]
)
def test_determine_status(
   text_ok,
   image_ok,
   category_ok,
   status,
   expected
):
   service = ModerationService()

   result = ModerationResponse(
        text_appropriate=text_ok,
        image_appropriate=image_ok,
        category_match=category_ok,
        status=status,
        reason="Test moderation result"
    )

   assert service.determine_status(result) == expected

@pytest.fixture
def moderation_service(monkeypatch):
   monkeypatch.setenv("GROQ_API_KEY", "test-key")
   monkeypatch.setenv("GROQ_MODERATION_MODEL", "test-model")
   monkeypatch.setenv(
      "GROQ_URL",
      "https://example.test/chat/completions"
   )

   return ModerationService()

def test_check_content_success(monkeypatch, moderation_service):
   expected = ModerationResponse(
        text_appropriate=True,
        image_appropriate=True,
        category_match=True,
        status="approved",
        reason="Listing is appropriate."
    )

   def fake_post(url, headers, json, timeout):
      assert url == "https://example.test/chat/completions"
      assert headers["Authorization"] == "Bearer test-key"
      assert json["model"] == "test-model"
      assert timeout == 30

      return httpx.Response(
         status_code=200,
         request=httpx.Request("POST", url),
         json={
            "choices": [
               {
                  "message": {
                     "content": expected.model_dump_json()
                  }
               }
            ]
         }
      )

   monkeypatch.setattr(httpx, "post", fake_post)

   result = moderation_service.check_content(
        title="Bosch bušilica",
        description="Iznajmljujem bušilicu.",
        category="Tools & garden",
        images=[]
    )

   assert result == expected

def test_check_content_timeout(monkeypatch, moderation_service):

   def fake_post(*args, **kwargs):
      raise httpx.TimeoutException("Request timed out")

   monkeypatch.setattr(httpx, "post", fake_post)

   with pytest.raises(ModerationError, match="AI service timeout"):
      moderation_service.check_content(
            title="Bosch bušilica",
            description="Iznajmljujem bušilicu.",
            category="Tools & garden",
            images=[]
        )

@pytest.mark.parametrize("status_code", [401, 429, 500])
def test_check_content_http_error(
    monkeypatch, moderation_service, status_code
):

    def fake_post(url, **kwargs):
        return httpx.Response(
            status_code=status_code,
            request=httpx.Request("POST", url)
        )

    monkeypatch.setattr(httpx, "post", fake_post)

    with pytest.raises(ModerationError, match="AI service unavailable"):
        moderation_service.check_content(
            title="Bosch bušilica",
            description="Iznajmljujem bušilicu.",
            category="Tools & garden",
            images=[]
        )

@pytest.mark.parametrize(
    "content",
    [
        "This listing is appropriate.",
        "{}",
        '{"status": "invalid_status"}'
    ]
)
def test_check_content_invalid_response(
    monkeypatch, moderation_service, content
):

    def fake_post(url, **kwargs):
        return httpx.Response(
            status_code=200,
            request=httpx.Request("POST", url),
            json={
                "choices": [
                    {
                        "message": {
                            "content": content
                        }
                    }
                ]
            }
        )

    monkeypatch.setattr(httpx, "post", fake_post)

    with pytest.raises(ModerationError, match="Invalid AI response"):
        moderation_service.check_content(
            title="Bosch bušilica",
            description="Iznajmljujem bušilicu.",
            category="Tools & garden",
            images=[]
        )