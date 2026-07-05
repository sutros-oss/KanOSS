from typing import Literal, Optional

from pydantic import BaseModel


class CompetitorData(BaseModel):
    name: str
    price: float
    discount: Optional[str] = None
    availability: Optional[str] = None
    url: Optional[str] = None
    address: Optional[str] = None
    distance: Optional[str] = None
    rating: Optional[str] = None
    reviewCount: Optional[str] = None


class LocalCompetitor(BaseModel):
    name: str
    address: str
    distance: Optional[str] = None
    priceRange: Optional[str] = None
    rating: Optional[str] = None
    reviewCount: Optional[str] = None
    type: Optional[str] = None


class DemandSignal(BaseModel):
    trend: str
    trendDirection: Literal["up", "down", "stable"]
    trendPercentage: float
    seasonality: str
    searchVolume: str
    priceVolatility: str


class PriceSimulationPoint(BaseModel):
    price: float
    expectedDemand: float
    expectedRevenue: float
    expectedProfit: float


class CustomerPersona(BaseModel):
    who: str
    ageRange: str
    whyTheyBuy: str
    whatTheyCareMost: str
    typicalBudget: str
    whereTheyShop: str
    priceSensitivity: Literal["low", "medium", "high"]


class InsertAnalysis(BaseModel):
    productInput: str
    productName: Optional[str] = None
    productCategory: Optional[str] = None
    businessType: Optional[Literal["online", "in_person"]] = "online"
    businessLocation: Optional[str] = None
    status: str = "pending"
    currentPrice: Optional[float] = None
    optimalPrice: Optional[float] = None
    marketAverage: Optional[float] = None
    revenueImpact: Optional[str] = None
    profitImpact: Optional[str] = None
    marketPosition: Optional[str] = None
    summary: Optional[str] = None
    keyInsight: Optional[str] = None
    recommendedAction: Optional[str] = None
    competitors: Optional[list[CompetitorData]] = None
    localCompetitors: Optional[list[LocalCompetitor]] = None
    demandSignals: Optional[DemandSignal] = None
    priceSimulation: Optional[list[PriceSimulationPoint]] = None
    customerPersona: Optional[CustomerPersona] = None
    webResearchSummary: Optional[str] = None
    internalDataSummary: Optional[str] = None
    hasInternalData: int = 0


class Analysis(InsertAnalysis):
    id: int
    createdAt: str
