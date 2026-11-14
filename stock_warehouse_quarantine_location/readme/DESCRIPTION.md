Warehouses get a **Quarantine Location**, next to the standard stock and
quality control locations, to hold the goods that are present in the
warehouse but must not be used until they are released.

The location is created together with the other warehouse locations, and for
the existing warehouses when the module is installed.

This module only adds the location. What the goods in quarantine count for is
set on the location itself, with the modules that exclude locations from the
available quantities or from the forecasted report.

**This location is not a quarantine by itself.** The goods in it can still be
reserved and delivered, and they still count in the available quantities and
in the forecasted report. To really hold them aside, combine it with other
modules, for instance:

- `stock_available_immediately_exclude_location`
  (OCA/stock-logistics-availability) to leave the location out of the
  available quantities;
- `stock_forecast_report_exclude_location`
  (OCA/stock-logistics-reporting) to leave it out of the forecasted report.
