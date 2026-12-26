"""
Meta Marketing API client for managing ad campaigns.
Uses the Marketing API (separate from Threads API) with ads_management token.
"""
import json
import logging
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
from sqlalchemy.orm import Session

import httpx

from config import settings
from models.ad_campaign import AdCampaign, CampaignObjective, CampaignStatus
from db.database import SessionLocal
from services.http_errors import raise_for_status

logger = logging.getLogger(__name__)

META_GRAPH_URL = "https://graph.facebook.com/v21.0"


class AdsManager:
    """Manage Meta ad campaigns via Marketing API."""

    def __init__(self, db: Optional[Session] = None):
        self.db = db or SessionLocal()
        self.token = settings.meta_access_token
        self.ad_account = f"act_{settings.meta_ad_account_id}"
        self.client = httpx.Client(timeout=30.0, params={"access_token": self.token})

    def _get(self, path: str, params: dict = None) -> dict:
        resp = self.client.get(f"{META_GRAPH_URL}/{path}", params=params or {})
        raise_for_status(resp)
        return resp.json()

    def _post(self, path: str, data: dict = None) -> dict:
        data = data or {}
        data["access_token"] = self.token
        resp = self.client.post(f"{META_GRAPH_URL}/{path}", data=data)
        raise_for_status(resp)
        return resp.json()

    def _delete(self, path: str) -> dict:
        resp = self.client.delete(f"{META_GRAPH_URL}/{path}", params={"access_token": self.token})
        raise_for_status(resp)
        return resp.json()

    def create_campaign(self, name: str, objective: CampaignObjective, budget_daily: float,
                       targeting: Optional[Dict] = None, is_ab_test: bool = False,
                       roas_target: Optional[float] = None, max_cpa: Optional[float] = None) -> AdCampaign:
        """Create a complete campaign (campaign + ad set + ad placeholder)."""
        # Step 1: Create Campaign
        campaign_data = {
            "name": name,
            "objective": objective.value,
            "status": "PAUSED",  # start paused, user activates
            "special_ad_categories": [],
        }
        camp_result = self._post(f"{self.ad_account}/campaigns", data=campaign_data)
        meta_campaign_id = camp_result.get("id")
        logger.info(f"Campaign created: {meta_campaign_id}")

        # Step 2: Create Ad Set
        targeting_json = targeting or {
            "geo_locations": {"countries": ["US"]},
            "age_min": 25,
            "age_max": 55,
        }
        adset_data = {
            "name": f"{name} - Ad Set",
            "campaign_id": meta_campaign_id,
            "billing_event": "IMPRESSIONS",
            "optimization_goal": "LEAD_GENERATION" if objective == CampaignObjective.LEADS else
                                 "REACH" if objective == CampaignObjective.AWARENESS else "LINK_CLICKS",
            "bid_strategy": "LOWEST_COST_WITHOUT_CAP",
            "daily_budget": int(budget_daily * 100),  # cents
            "targeting": json.dumps(targeting_json),
            "status": "PAUSED",
        }
        adset_result = self._post(f"{self.ad_account}/adsets", data=adset_data)
        meta_adset_id = adset_result.get("id")
        logger.info(f"Ad set created: {meta_adset_id}")

        # Step 3: Create Ad (placeholder creative)
        ad_data = {
            "name": f"{name} - Ad",
            "adset_id": meta_adset_id,
            "creative": json.dumps({
                "object_story_spec": {
                    "page_id": settings.threads_app_id,
                    "link_data": {
                        "link": "https://example.com",
                        "message": "Learn more about our Shopify migration services.",
                    },
                }
            }),
            "status": "PAUSED",
        }
        ad_result = self._post(f"{self.ad_account}/ads", data=ad_data)
        meta_ad_id = ad_result.get("id")
        logger.info(f"Ad created: {meta_ad_id}")

        # Save to DB
        campaign = AdCampaign(
            name=name,
            objective=objective,
            budget_daily=budget_daily,
            targeting=json.dumps(targeting_json),
            status=CampaignStatus.PAUSED,
            is_ab_test=is_ab_test,
            roas_target=roas_target or settings.ads_roas_target,
            max_cpa=max_cpa or settings.ads_max_cpa,
            meta_campaign_id=meta_campaign_id,
            meta_adset_id=meta_adset_id,
            meta_ad_id=meta_ad_id,
        )
        self.db.add(campaign)
        self.db.commit()
        self.db.refresh(campaign)
        logger.info(f"Campaign #{campaign.id} saved to DB")
        return campaign

    def update_status(self, campaign_id: int, status: CampaignStatus) -> Optional[AdCampaign]:
        """Pause or activate a campaign."""
        campaign = self.db.query(AdCampaign).filter(AdCampaign.id == campaign_id).first()
        if not campaign:
            logger.warning(f"Campaign {campaign_id} not found")
            return None

        meta_status = "ACTIVE" if status == CampaignStatus.ACTIVE else "PAUSED"
        try:
            # Update all levels
            if campaign.meta_campaign_id:
                self._post(f"{campaign.meta_campaign_id}", data={"status": meta_status})
            if campaign.meta_adset_id:
                self._post(f"{campaign.meta_adset_id}", data={"status": meta_status})
            if campaign.meta_ad_id:
                self._post(f"{campaign.meta_ad_id}", data={"status": meta_status})

            campaign.status = status
            self.db.commit()
            logger.info(f"Campaign {campaign_id} -> {status.value}")
        except Exception as e:
            logger.error(f"Failed to update campaign {campaign_id}: {e}")
            raise
        return campaign

    def get_insights(self, campaign_id: int) -> Optional[Dict]:
        """Fetch performance insights for a campaign from Meta API."""
        campaign = self.db.query(AdCampaign).filter(AdCampaign.id == campaign_id).first()
        if not campaign or not campaign.meta_campaign_id:
            return None

        try:
            insights = self._get(f"{campaign.meta_campaign_id}/insights", params={
                "fields": "impressions,clicks,spend,actions,cost_per_action_type,ctr,cpc,cpm",
                "date_preset": "last_7d",
            })
            data = insights.get("data", [{}])[0] if insights.get("data") else {}

            # Parse actions
            actions = {a.get("action_type"): int(a.get("value", 0)) for a in data.get("actions", [])}
            leads = actions.get("lead", 0)
            conversions = actions.get("offsite_conversion", 0)
            spend = float(data.get("spend", 0))
            cpa = spend / leads if leads > 0 else None
            roas = (conversions * 100) / spend if spend > 0 else None  # rough ROAS

            # Update campaign record
            campaign.impressions = int(data.get("impressions", 0))
            campaign.clicks = int(data.get("clicks", 0))
            campaign.spend = spend
            campaign.leads_count = leads
            campaign.cpa = cpa
            campaign.roas = roas
            self.db.commit()

            return {
                "impressions": campaign.impressions,
                "clicks": campaign.clicks,
                "spend": campaign.spend,
                "leads": campaign.leads_count,
                "cpa": campaign.cpa,
                "roas": campaign.roas,
                "ctr": data.get("ctr"),
                "cpc": data.get("cpc"),
                "cpm": data.get("cpm"),
            }
        except Exception as e:
            logger.error(f"Failed to get insights for campaign {campaign_id}: {e}")
            return None

    def auto_optimize(self):
        """Check all active campaigns and pause those exceeding CPA target."""
        campaigns = (
            self.db.query(AdCampaign)
            .filter(AdCampaign.status == CampaignStatus.ACTIVE)
            .all()
        )
        for campaign in campaigns:
            insights = self.get_insights(campaign.id)
            if not insights:
                continue
            if campaign.max_cpa and insights.get("cpa") and insights["cpa"] > campaign.max_cpa:
                logger.warning(f"Campaign {campaign.id} CPA ${insights['cpa']:.2f} > max ${campaign.max_cpa:.2f}. Pausing...")
                self.update_status(campaign.id, CampaignStatus.PAUSED)
                self._notify_telegram(f"🔴 Campaign '{campaign.name}' auto-paused. CPA ${insights['cpa']:.2f} > ${campaign.max_cpa:.2f}")
            elif campaign.roas_target and insights.get("roas") and insights["roas"] >= campaign.roas_target:
                # Scale budget if ROAS is good
                new_budget = campaign.budget_daily * 1.2 if campaign.budget_daily else None
                if new_budget:
                    try:
                        if campaign.meta_adset_id:
                            self._post(f"{campaign.meta_adset_id}", data={
                                "daily_budget": int(new_budget * 100),
                            })
                            campaign.budget_daily = new_budget
                            self.db.commit()
                            logger.info(f"Campaign {campaign.id} budget scaled to ${new_budget:.0f}")
                    except Exception as e:
                        logger.error(f"Budget scaling failed: {e}")

    def list_campaigns(self, status: Optional[CampaignStatus] = None) -> List[AdCampaign]:
        """List campaigns from DB."""
        query = self.db.query(AdCampaign)
        if status:
            query = query.filter(AdCampaign.status == status)
        return query.order_by(AdCampaign.created_at.desc()).all()

    def _notify_telegram(self, message: str):
        """Send alert to Telegram."""
        if not settings.telegram_bot_token or not settings.telegram_chat_id:
            return
        try:
            from telegram import Bot
            import asyncio
            async def send():
                bot = Bot(settings.telegram_bot_token)
                await bot.send_message(chat_id=settings.telegram_chat_id, text=message)
            asyncio.run(send())
        except Exception as e:
            logger.error(f"Telegram notification failed: {e}")

    def close(self):
        self.client.close()
        self.db.close()