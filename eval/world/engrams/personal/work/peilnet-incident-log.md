+++
title = "Peilnet incident log"
tags = ["work", "peilnet", "incidents", "log"]
+++

# Peilnet incidents

Only the ones a customer noticed or could have noticed. Small stuff stays
in the tracker. Per entry: what happened, why, what we did, what is still
open. Write it the same day, while it is fresh.

2026-02-03: A gateway at Dender-Oost is down for 6 hours. Middle of the
pilot, one of the remote sites. The cause: the mobile connection dropped and
the gateway did not reconnect by itself. Nobody saw it for hours because
the alarm for a silent gateway went to a mailbox nobody reads at night.
Their field crew restarted it in the morning, with Arno on the phone.
Readings of those hours: gone, the gateway did not keep them. Geert asked
politely whether this would happen often. Not a good look in a pilot.
Follow-up: gateways must keep readings when the line is down and send them
later, see [[work/adr-004-gateway-buffer.md]]. Also: the silent-gateway
alarm now goes to a person, not a mailbox.

2026-02-17: Two pilot sensors at Dender-Oost stop working in the frost.
Both at exposed sites, both with batteries that looked fine the week
before. In the cold the voltage drops, the sensor thinks the battery is
empty and shuts down. Replaced both batteries with their
crew. Lesson: our battery figures are fine-weather figures. This is where
the battery project really started. The open question is how much faster
batteries go in frost; Arno is measuring. Told Geert honestly. He was
calmer than his field crew, who had to drive out in the cold.

2026-03-19: A full database disk loses 50 minutes of readings. Not at
the customer, on our side. The disk filled faster than anyone had worked out,
and the only warning came when it was already too late. Readings of
those minutes could not be recovered, for all sensors. Small gap in the
charts, but a gap. We grew the disk the same afternoon. Follow-up: a disk
alarm well before full, and a check of how fast the store grows, every
month. Told Dender-Oost in the weekly mail, they did not react. It hurt
to write that, because we had talked about this exact risk.

2026-06-30: An expired certificate takes the Peilnet app down for 3
hours. In the morning, of course, when everyone logs in. Customers saw an
error page. The cause: the certificate was renewed by hand every time, and
this time nobody did. The reminder was in the calendar of somebody on
holiday. Renewed it, app back. Follow-up: renew automatically, see
[[work/adr-007-certificate-renewal.md]]. Embarrassing, plain and simple.
Wrote to both customers the same day. Vlaamse Kreken
([[work/customer-vlaamse-kreken.md]]) had just signed; Sofie asked whether
this kind of thing is in our tests. Fair question.

2026-09-22: Five sensors at Vlaamse Kreken send no data. A week after
go-live. All on the same creek, all behind the same gateway, so first
guess was the gateway. It was not: a farmer had parked a trailer with
metal sheets right in the line between the sensors and the gateway. Took
most of the day to find out. Their field team asked him to move it, data
came back by itself. Follow-up: on the next site walks, look at what
could stand in the way, not only at what stands there now. Sofie found it
funny, luckily. Mentioned in her weekly report.

2026-11-12: The sync for Dender-Oost stops for 4 hours after the 2.3
update ([[work/release-notes-peilnet-2-3.md]]). The update itself went
fine; the export job for Dender-Oost had a setting that the new version
read differently. No readings lost, only late: they arrived once the job
ran again. Dender-Oost noticed before we did, which is the wrong way
round. Fixed the setting, added a check that warns us when the job is
late. Customer: [[work/customer-dender-oost-2026-06.md]]. Said sorry to
Geert. Something around the release broke, not the release itself.
Need a proper checklist for release nights, with the
customer-specific bits on it.

Things that keep coming back:
- alarms that go to the wrong place, or to nobody
- things done by hand that nobody remembers
- customers who notice before we do
