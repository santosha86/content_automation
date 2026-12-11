export PATH := $(HOME)/.local/bin:$(PATH)
CONDA_ENV := /Users/santosh_work/Work/Development/Environments/content_automation_env
PYTHON := $(CONDA_ENV)/bin/python

setup:
	conda create --prefix $(CONDA_ENV) python=3.11 -y
	$(PYTHON) -m pip install -r requirements.txt
	@echo "Now edit .env with your API keys (see README)."

video:
	$(PYTHON) -m pipeline.run

video-topic:
	$(PYTHON) -m pipeline.run --topic "$(TOPIC)"

plan:
	$(PYTHON) -m pipeline.plan

plan-topic:
	$(PYTHON) -m pipeline.plan --topic "$(TOPIC)"

eval:
	$(PYTHON) -m pipeline.evalharness

dashboard:
	$(PYTHON) -m uvicorn pipeline.ui.server:app --port 8420 --reload

# Dry-run by default (prints what WOULD post). Add --live + creds to actually publish:
#   make publish SLUG=2026-07-11-... ARGS=--live
publish:
	$(PYTHON) -m pipeline.publisher $(SLUG) $(ARGS)

# Week of LinkedIn/X posts -> Typefully. Check first; drafts only, never scheduled or posted.
#   make social-check WEEK=week-01      make social-drafts WEEK=week-01
social-check:
	$(PYTHON) -m pipeline.typefully content/$(WEEK)

social-drafts:
	$(PYTHON) -m pipeline.typefully content/$(WEEK) --send $(ARGS)

# One topic -> LinkedIn post + X thread + carousel (PDF + PNGs) in output/social/<name>/.
#   make social TOPIC="RAG or fine-tuning?"          (files only)
#   make social TOPIC="..." ARGS=--typefully         (also ONE Typefully draft, never scheduled)
#   make social SLUG=2026-07-11-...                  (from a finished video run)
social:
	$(PYTHON) -m pipeline.social $(SLUG) --topic "$(TOPIC)" $(ARGS)

# Today's topic picks for LinkedIn and X -> output/briefs/<date>.md
brief:
	$(PYTHON) -m pipeline.brief

# What is in Typefully:  make social-list            (all)
#                        make social-list STATUS=scheduled | published | draft
social-list:
	$(PYTHON) -m pipeline.typefully --list $(STATUS)

# Weekly flow: plan -> read -> approve -> schedule. Only approved posts get a publish time.
#   make week-plan                         (next 7 days; DAYS=4 for fewer)
#   make social-show WEEK=2026-12-14       (read everything with its time)
#   make social-approve WEEK=2026-12-14    (IDS=id1,id2 for some; default all that pass the checks)
#   make social-schedule WEEK=2026-12-14
week-plan:
	$(PYTHON) -m pipeline.week --days $(or $(DAYS),7)

social-show:
	$(PYTHON) -m pipeline.typefully content/$(WEEK) --show

social-approve:
	$(PYTHON) -m pipeline.typefully content/$(WEEK) --approve $(or $(IDS),all)

social-schedule:
	$(PYTHON) -m pipeline.typefully content/$(WEEK) --schedule

# Voice video: script -> you record voice.m4a in the folder -> video.mp4
#   make video-script TOPIC="RAG or fine-tuning?" NOTES="facts and source to use"
#   make video-build VIDEO=rag-or-fine-tuning
video-script:
	$(PYTHON) -m pipeline.voicevideo script --topic "$(TOPIC)" --notes "$(NOTES)"

video-build:
	$(PYTHON) -m pipeline.voicevideo build content/videos/$(VIDEO)

# Weekly learning from Typefully's numbers. Run learn-probe once first.
learn:
	$(PYTHON) -m pipeline.learn

learn-probe:
	$(PYTHON) -m pipeline.learn --probe

# Mac only: Saturdays 08:00 plan the week and put plain drafts in Typefully.
timer-install:
	$(PYTHON) scripts/mac_timer.py install

timer-remove:
	$(PYTHON) scripts/mac_timer.py remove

.PHONY: video-script video-build learn learn-probe timer-install timer-remove week-plan social-show social-approve social-schedule brief social-list social social-check social-drafts setup video video-topic plan plan-topic eval dashboard publish
