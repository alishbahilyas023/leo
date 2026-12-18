from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError

from app.database import Database
from app.models import Company, NewsArticle, Report, StockPrice


@pytest.fixture
def database(tmp_path):
    db = Database(tmp_path / "test.db")
    db.initialize()
    yield db
    db.close()


def test_schema_and_round_trip(database):
    database.initialize()  # Startup is safe to repeat.
    database.check_connection()
    assert set(inspect(database.engine).get_table_names()) == {
        "companies", "stock_prices", "news_articles", "reports"
    }
    with database.session_factory.begin() as session:
        company = Company(symbol="TEST", name="Example Company")
        session.add_all([
            company,
            StockPrice(
                company=company, trade_date=date(2026, 1, 5),
                open_price=Decimal("100.25"), high_price=Decimal("104.00"),
                low_price=Decimal("99.00"), close_price=Decimal("102.50"), volume=1000,
            ),
            NewsArticle(title="Example news", url="https://example.com/article", source="Example"),
            Report(company=company, report_date=date(2026, 1, 5), title="Example report",
                   content="Test report", model_name="qwen2.5:3b"),
        ])

    with database.session_factory() as session:
        price = session.scalar(select(StockPrice))
        assert price.close_price == Decimal("102.5000")
        assert price.company.symbol == "TEST"
        assert session.scalar(select(NewsArticle)).company_id is None
        assert session.scalar(select(Report)).company.symbol == "TEST"


def test_company_symbols_are_unique(database):
    with database.session_factory.begin() as session:
        session.add(Company(symbol="TEST", name="First"))
    with pytest.raises(IntegrityError), database.session_factory.begin() as session:
        session.add(Company(symbol="TEST", name="Duplicate"))


def test_foreign_keys_are_enforced(database):
    with pytest.raises(IntegrityError), database.session_factory.begin() as session:
        session.add(Report(company_id=999, report_date=date(2026, 1, 5), title="Test",
                           content="Test", model_name="qwen2.5:3b"))


def test_daily_price_is_unique_per_company(database):
    with database.session_factory.begin() as session:
        company = Company(symbol="TEST", name="Example Company")
        session.add(company)
        session.flush()
        company_id = company.id
    prices = dict(company_id=company_id, trade_date=date(2026, 1, 5),
                  open_price=10, high_price=10, low_price=10, close_price=10, volume=1)
    with database.session_factory.begin() as session:
        session.add(StockPrice(**prices))
    with pytest.raises(IntegrityError), database.session_factory.begin() as session:
        session.add(StockPrice(**prices))
