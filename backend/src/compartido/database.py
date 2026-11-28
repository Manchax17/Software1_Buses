"""Motor, fábrica de sesiones y dependencia de base de datos asíncrona."""

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from compartido.config import settings

engine = create_async_engine(
    settings.async_database_url,
    echo=settings.debug,
    pool_pre_ping=True,
)

SessionFactory = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_session() -> AsyncIterator[AsyncSession]:
    """Dependencia FastAPI que entrega una sesión por petición."""

    async with SessionFactory() as session:
        yield session


async def dispose_engine() -> None:
    """Cierra el pool al apagar la aplicación."""

    await engine.dispose()
