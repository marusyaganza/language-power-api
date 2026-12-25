from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from core.database import Base


class Text(Base):
    """A text the user pasted to read and save words from: subtitles, lyrics, a dialogue."""

    __tablename__ = "texts"
    __table_args__ = (
        # The list: one user's texts in a language, newest first.
        Index("ix_texts_user_id_language_created_at", "user_id", "language", "created_at"),
    )
    # The UPDATE returns the new updated_at too (the INSERT returns its
    # defaults anyway), so it's never expired and lazily reloaded.
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    language: Mapped[str]
    title: Mapped[str | None]  # optional: the list shows the start of the body instead
    body: Mapped[str]  # as pasted: line breaks kept, nothing stripped

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
