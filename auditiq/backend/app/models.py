"""
All Pydantic models for Deloitte live here. No model definitions anywhere else.
"""
from __future__ import annotations

from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field, computed_field


class BusinessModel(str, Enum):
    B2B = "B2B"
    B2C = "B2C"
    D2C = "D2C"
    B2B2C = "B2B2C"
    MIXED = "Mixed"


class RevenueBand(str, Enum):
    UNDER_1CR = "<1Cr"
    ONE_5CR = "1-5Cr"
    FIVE_25CR = "5-25Cr"
    TWENTY5_100 = "25-100Cr"
    OVER_100CR = ">100Cr"


class CompanyProfile(BaseModel):
    # Identity
    company_name: str
    gstin: Optional[str] = None
    cin: Optional[str] = None
    company_website: Optional[str] = None
    city: str
    state: Optional[str] = None
    incorporation_year: Optional[int] = None

    # Business
    sector: str
    sub_sector: Optional[str] = None
    industry: Optional[str] = None
    sub_industry: Optional[str] = None
    business_model: Optional[BusinessModel] = None
    customer_type: Optional[str] = None
    competitors: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    employee_count: Optional[int] = None
    product_service_desc: Optional[str] = None

    # Financials (all in Crore INR)
    revenue_cr: float
    ebitda_cr: float
    pat_cr: Optional[float] = None
    total_debt_cr: float
    cash_cr: float = 0.0
    capex_cr: Optional[float] = None
    revenue_growth_pct: Optional[float] = None

    # Valuation context
    valuation_purpose: Optional[str] = None

    @computed_field
    @property
    def ebitda_margin(self) -> float:
        return round(self.ebitda_cr / self.revenue_cr * 100, 2) if self.revenue_cr else 0.0

    @computed_field
    @property
    def revenue_band(self) -> RevenueBand:
        r = self.revenue_cr
        if r < 1:
            return RevenueBand.UNDER_1CR
        if r < 5:
            return RevenueBand.ONE_5CR
        if r < 25:
            return RevenueBand.FIVE_25CR
        if r < 100:
            return RevenueBand.TWENTY5_100
        return RevenueBand.OVER_100CR


class PeerData(BaseModel):
    ticker: str
    company_name: str
    sector: Optional[str] = None
    industry: Optional[str] = None
    market_cap_cr: Optional[float] = None
    enterprise_value_cr: Optional[float] = None
    revenue_cr: Optional[float] = None
    ebitda_cr: Optional[float] = None
    ev_ebitda: Optional[float] = None
    ev_revenue: Optional[float] = None
    ebitda_margin: Optional[float] = None
    revenue_growth: Optional[float] = None
    country: Optional[str] = None
    business_summary: Optional[str] = None
    employee_count: Optional[int] = None
    similarity_score: float = 0.0
    similarity_rationale: str = ""
    is_private: bool = False
    data_fetched_at: str = ""


class ValuationResult(BaseModel):
    equity_value_low_cr: float
    equity_value_mid_cr: float
    equity_value_high_cr: float

    ev_ebitda_low: Optional[float] = None
    ev_ebitda_mid: Optional[float] = None
    ev_ebitda_high: Optional[float] = None

    ev_revenue_low: Optional[float] = None
    ev_revenue_mid: Optional[float] = None
    ev_revenue_high: Optional[float] = None

    primary_method: Literal["EV/EBITDA", "EV/Revenue"]
    private_discount_applied: float
    discount_reason: str
    peer_count_used: int

    peers_used: list[str] = Field(default_factory=list)
    ev_multiples_raw: list[float] = Field(default_factory=list)
    anchor_companies_used: list[str] = Field(default_factory=list)
    universe_size: int = 0
    data_fetched_at: str = ""
    blended: bool = False


class ForensicFlag(BaseModel):
    flag_id: str
    name: str
    severity: Literal["HIGH", "MEDIUM", "LOW"]
    triggered: bool
    detail: str
    recommendation: str
    source: str


class ValuationReport(BaseModel):
    session_id: str
    company_name: str
    profile: CompanyProfile
    peers: list[PeerData]
    valuation: ValuationResult
    forensic_flags: list[ForensicFlag]
    narrative: str
    pdf_path: Optional[str] = None
    generated_at: str


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    session_id: str
    message: str


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    stage: str
    profile_complete: bool
    report: Optional[ValuationReport] = None
