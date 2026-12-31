"""Composition root for production agents. Handlers are bound to their own context."""

from functools import partial

from agents.production.artifacts import AGENT_ID
from core.registry import Agent, Registry
from infrastructure.worker import process, sync_one
from services.llm.gemini import Gemini
from services.research.sources import Crossref, Wikipedia
from workflows.assisted import tick
from workflows.visual_graph import visual_tick
from workflows.voice import production_tick

TITLE = "YouTube Channel Agent"
STEPS = ("content", "sync-review", "voice", "visual", "assisted")


def catalog():
    return [dict(agent_id=AGENT_ID, title=TITLE, capabilities=list(STEPS))]


def content_step(store, settings):
    if settings is None:
        return partial(sync_one, store)
    search = tuple(
        engine
        for enabled, engine in ((settings.search, Wikipedia()), (settings.crossref, Crossref()))
        if enabled
    )
    return partial(process, store, settings, Gemini(settings), search)


def registry(context, settings):
    return Registry(
        Agent(
            AGENT_ID,
            TITLE,
            (
                ("content" if settings else "sync-review", content_step(context.store, settings)),
                ("voice", partial(production_tick, context.store, context.projects)),
                ("visual", partial(visual_tick, context.store, context.projects, None)),
                ("assisted", partial(tick, context)),
            ),
        )
    )
