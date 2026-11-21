from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    """Кожна помилка API, окрім валідації запиту (422), яка зберігає список
    проблем FastAPI.
    """

    detail: str = Field(
        description="Що пішло не так, із назвою того, чого бракує або що некоректне.",
        examples=["No schedule for region: lvivska-oblast."],
    )
