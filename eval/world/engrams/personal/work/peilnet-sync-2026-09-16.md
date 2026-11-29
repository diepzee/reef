+++
title = "Peilnet sync 16 September — Vlaamse Kreken live"
tags = ["work", "peilnet", "sync", "vlaamse-kreken"]
+++

# Peilnet sync, 16 September 2026

Lotte, Arno, me. Okan sent his figures the evening before, as always. Long one today; the first sync after go-live at Vlaamse Kreken ([[work/customer-vlaamse-kreken.md]]), and the first after 2.2.

## Numbers

- 27 open issues. Up again, as expected after a go-live. Most of the new ones are small things the Vlaamse Kreken people found in their first hours: labels, a sort order, a chart that starts at the wrong day.
- On day one at Vlaamse Kreken, 59 of the 60 sensors sent readings. For a first day, with the last installs only just done, that's fine by me.

## The silent sensor

- VK-044: the one that sent nothing on day one.
- Arno looked at the logs: it reaches the gateway now and then and loses the line again. Not the sensor, not the firmware. Almost certainly the antenna, it sits low against a sluice wall.
- New antenna on 18 September. Arno goes himself, with the installer.
- Until then it's in the list as known, so the silent-sensor alarm doesn't keep firing at their people. Sofie knows.

## 2.2 upgrade

- The upgrade to 2.2 on the night of 6 September took 38 minutes. Faster than we said, and nobody at a customer noticed. See [[work/release-notes-peilnet-2-2.md]].
- One thing to remember: the database migration was most of that time. Next upgrade that touches the readings tables, plan for more, not less. And tell the customers the night before, even when we expect nobody to notice.
- Reading interval per customer is in. Vlaamse Kreken hasn't changed theirs yet. Wait and see.

## Sofie and the weekly report

- Sofie gets the first weekly water-level report on 21 September. Every Monday after that.
- Lotte made the layout. Sofie saw a draft and wanted the creeks in the order she drives past them, not by sensor number. Fair, and cheap. Done.
- The report goes out by e-mail from Peilnet itself, not from my mailbox. Took some convincing of Arno, but it means it still goes out when nobody is at a desk.
- What if a week has gaps? We show them, greyed out, with a line saying which sensor and for how long. No smoothing over. Sofie liked that more than expected.

## Alerts

- Text messages as in [[work/adr-008-text-message-alerts.md]]. Arno has the text part working on staging. The limit per sensor works too, tested with the pond sensors and a bucket.
- Alert screens: second round. Better. Still one colour too many, and said so, again.
- Launch: not before the Vlaamse Kreken install has settled. Better a few weeks later than texts switched on while we're still finding sensors with bad antennas. Talk to Sofie first, then fix a date.

## Dender-Oost

- Quiet. The weekly CSV export keeps running and nobody there has complained.
- Geert asked in passing whether texts are coming for them too. Told him: after Vlaamse Kreken, not before. He seemed fine with that.

## People

- Okan stretched thin: the weekly report, the health dashboard, and the questions from both customers. Arno offered to take the report job over once it's stable. Good.
- Arno's battery days stay as they are until the battery work is done.

## Loose ends

- [ ] new antenna for vk-044 on 18 September (Arno)
- [ ] first weekly report: check it in my own inbox before Sofie sees it
- [ ] go-live write-up for the team, short, with the good and the not-so-good
- [ ] ask Sofie how the installers found working with our app on site
- [ ] list for Okan of which questions from Sofie can wait a week
- [ ] alerts launch date: propose one after talking to Sofie
- [ ] note for the next upgrade: plan the migration time on purpose, don't guess
- [ ] check that sensors which send nothing at all get flagged on the overview screen as well, not only in the alarm list
