# Storage estimate: raw readings for 24 months

Okan Sevindik, 26 March 2026. For ADR-005.

## Assumptions

- 150 sensors. A round figure to size against, not a forecast.
- One reading every 15 minutes per sensor, as now.
- That is 35,040 readings per sensor per year.
- Retention of raw readings goes from 12 to 24 months.

## Readings

At 150 sensors, 24 months of raw readings come to 10,512,000 readings.

(150 sensors × 35,040 readings × 2 years.)

## On disk

One stored reading takes about 1.1 kB with its indexes. Measured, not
guessed.

At 150 sensors, 24 months of raw readings take about 12 gigabytes.

The hourly averages are small next to this and do not change the picture.

## Backups

Database backups are kept for 35 days. A bigger database means bigger
backups, and a full restore takes longer. Worth timing on staging.

## Disk and cost

- The database disk grows by 50 gigabytes. That is enough for the extra raw
  readings, with room to spare.
- The database disk costs 0.28 euro per gigabyte per month.
- So: 50 × 0.28 euro = 14 euro a month more.

## Not included

- Customers beyond 150 sensors. Above that, run this again.
- Shorter reading intervals. A sensor that reads more often fills the disk
  faster, in proportion.
