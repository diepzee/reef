+++
title = "ADR-008 text-message alerts"
tags = ["work", "peilnet", "adr", "alerts"]
+++

# ADR-008: which alerts go by text message

Decided: 27 August 2026.

## Background

The alerts project ([[work/project-brief-peilnet-alerts.md]]) promises alerts that reach people in the field. E-mail doesn't wake anyone up at night; a text does. But a text for every alarm and people switch them off within a week. Levels as in [[work/peilnet-alarm-levels.md]], checked as in [[work/adr-003-alarm-check.md]].

## Decision

Per level:

- P1: by e-mail
- P2: by e-mail
- P3: by text message. Nothing else goes by text.

Peilnet sends at most one text message per sensor every 30 minutes. A sensor that goes over and under its level all night gives one text, then quiet, then one more if it's still at it.

## Why

- A text has to mean "go and look now". Only the top level means that.
- A fast rise on its own isn't always a problem; a creek can rise quickly and stop well short of the top.
- The limit per sensor keeps a bad night from becoming a flood of messages. Counted per sensor, so one noisy sensor doesn't hide another.

## Open

- Who pays for the texts. Probably us, inside the price. Check with sales before launch.
- Whether customers can turn on texts for the middle level themselves. Not now. Ask again after the first winter.
