from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint, false
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from core.database import Base

if TYPE_CHECKING:
    from games.models import WordProgress
    from users.models import User


class Word(Base):
    __tablename__ = "words"
    __table_args__ = (
        UniqueConstraint("user_id", "uuid", name="uq_user_word_uuid"),
        CheckConstraint("array_length(defs, 1) IS NOT NULL", name="ck_words_defs_not_empty"),
        CheckConstraint("gender IN ('masculine', 'feminine', 'both')", name="ck_words_gender"),
        # "Used before" in the image picker: the user's images for one meaning.
        Index("ix_words_user_id_img_meaning", "user_id", "img_meaning"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)

    uuid: Mapped[str | None] = mapped_column(index=True)  # null => custom word
    name: Mapped[str] = mapped_column(index=True)
    language: Mapped[str] = mapped_column(index=True)
    fl: Mapped[str]  # part of speech
    stems: Mapped[list[str]] = mapped_column(ARRAY(String), server_default="{}")
    defs: Mapped[list[str]] = mapped_column(ARRAY(String), server_default="{}")
    audio_url: Mapped[str | None]
    transcription: Mapped[str | None]
    img_url: Mapped[str | None]
    img_desc: Mapped[str | None]  # caption of img_url
    # `image_meaning(...)` of the word when img_url was picked in the image
    # picker; None for a typed URL or no image (images/meaning.py).
    img_meaning: Mapped[str | None]
    gender: Mapped[str | None]  # "masculine" | "feminine" | "both" | None
    offensive: Mapped[bool] = mapped_column(default=False, server_default=false())  # dictionary label
    notes: Mapped[str | None]  # the user's own text about the word
    etymology: Mapped[str | None]  # where the word comes from

    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped["User"] = relationship(back_populates="words", lazy="raise")
    examples: Mapped[list["Example"]] = relationship(back_populates="word", cascade="all, delete-orphan", lazy="raise")
    progress: Mapped[list["WordProgress"]] = relationship(
        back_populates="word", cascade="all, delete-orphan", lazy="raise"
    )


class Example(Base):
    __tablename__ = "word_examples"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    word_id: Mapped[int] = mapped_column(ForeignKey("words.id", ondelete="CASCADE"), index=True)
    text: Mapped[str]
    translation: Mapped[str | None]

    word: Mapped["Word"] = relationship(back_populates="examples", lazy="raise")


class SearchCount(Base):
    """What an account has used in a language, for the demo's per-account limits.

    `kind` (`core.count_kind.CountKind`) says what: dictionary searches
    (`searches_per_language`) or generated examples (`examples_per_language`).
    """

    __tablename__ = "search_counts"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    kind: Mapped[str] = mapped_column(primary_key=True)
    language: Mapped[str] = mapped_column(primary_key=True)
    count: Mapped[int]


class DailySearchCount(Base):
    """What everyone together has used in a language on a UTC day, for the demo's daily limits.

    `kind` as in `SearchCount`: `daily_searches_per_language` or `daily_examples_per_language`.
    """

    __tablename__ = "daily_search_counts"

    day: Mapped[date] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(primary_key=True)
    language: Mapped[str] = mapped_column(primary_key=True)
    count: Mapped[int]
