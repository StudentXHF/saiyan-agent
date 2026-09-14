from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class UserProfile(BaseModel):
    identity: str = Field(default='研究生')
    school: str = ''
    major: str = ''
    skills: str = ''
    team_mode: Literal['个人', '团队', '不限'] = '个人'
    team_size: int = Field(default=1, ge=1, le=50)
    has_advisor: Literal['有', '无', '不确定'] = '不确定'
    interests: str = ''
    weekly_hours: int = Field(default=8, ge=0, le=168)
    registration_fee_budget: float = Field(default=0, ge=0)
    development_budget: float = Field(default=0, ge=0)
    format_preference: Literal['线上优先', '线下可接受', '不限'] = '线上优先'
    region_limit: str = ''
    cash_prize_priority: bool = True
    deadline_start: str = ''
    deadline_end: str = ''


class TaskCreate(BaseModel):
    title: str = '竞赛检索任务'
    mode: Literal['offline', 'real'] = 'offline'
    profile: UserProfile
    natural_language: str = ''


class URLSourceCreate(BaseModel):
    url: str
    label: str = ''


class TaskItemUpdate(BaseModel):
    status: Literal['todo', 'doing', 'done']
