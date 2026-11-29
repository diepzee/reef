+++
title = "Peilnet sensor specs"
tags = ["work", "peilnet", "sensor", "reference"]
+++

# Peilnet sensor specs

The numbers people keep asking me. From the hardware sheet and Arno's
measurements, checked after the kick-off
([[work/peilnet-v2-kickoff-2025-09-08.md]]). See also
[[work/project-brief-peilnet-v2.md]].

## Sensor

- It measures the water level to within 5 millimetres. Good enough for
  creeks and ditches; for a sluice they sometimes want better, and then the
  answer is "not with this sensor".
- Sends a reading every 15 minutes in v2.
- Battery: lasts 14 months on one battery at that interval. Less in frost,
  how much less nobody knows yet.
- Pressure sensor in a tube, fixed to a post or a bridge pier. Needs a
  bit of water above it at all times, so not for ditches that run dry.
- Radio to the gateway, not straight to the mobile network.

## Gateway

- One gateway serves up to 30 sensors.
- Needs mobile coverage and a spot out of sight. Power from the grid where we can,
  solar panel where we cannot.
- Range depends a lot on trees and buildings. Always do a site walk.

## Cost

- Building one Peilnet sensor costs Kwelwater 185 euro: parts, assembly
  and testing. Without installation, without our time.
- Gateways are a separate line, ask Arno for the current figure.

## Don't say to customers

- the build cost
- that battery life is measured on a handful of test sensors only
- anything about a new sensor model; there is none planned
