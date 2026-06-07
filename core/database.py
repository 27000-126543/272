from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy.pool import QueuePool
from core.config import config


Base = declarative_base()


def get_database_url():
    db = config.database
    return f"mysql+pymysql://{db['username']}:{db['password']}@{db['host']}:{db['port']}/{db['database']}?charset=utf8mb4"


def create_db_engine():
    engine = create_engine(
        get_database_url(),
        poolclass=QueuePool,
        pool_size=config.database["pool_size"],
        max_overflow=config.database["max_overflow"],
        pool_timeout=config.database["pool_timeout"],
        pool_recycle=3600,
        pool_pre_ping=True,
        echo=False,
        isolation_level="READ COMMITTED"
    )

    @event.listens_for(engine, "connect")
    def connect(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("SET SESSION tx_isolation='READ-COMMITTED'")
        cursor.close()

    return engine


engine = create_db_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_db_session():
    return SessionLocal()
