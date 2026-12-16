# ANPR evaluation on the sample image set

Generated 2026-12-15T21:03:58.303829+00:00 by `scripts/evaluate_anpr.py` on Windows-11-10.0.26300-SP0 (CPU only).

> Small hand-labelled sanity set from Wikimedia Commons (labels transcribed by eye). Not a benchmark;
> not representative of Queen Wash camera angles. Re-run on site footage before go-live.

| Metric | Value |
|---|---|
| images evaluated | 30 |
| labelled images | 28 |
| expected plates | 29 |
| plate recall | 0.828 |
| auto accept recall | 0.828 |
| wrong auto accepts | 1 |
| min support | 2 |
| uncorroborated threshold | 0.97 |
| corroborated auto accept recall | 0.759 |
| wrong corroborated auto accepts | 0 |
| mean char accuracy | 0.884 |
| latency ms median | 1385.3 |
| latency ms p90 | 2688.6 |
| model load seconds | 2.38 |
| threshold | 0.85 |

## Per image

| Image | Expected | Read (valid, conf, support) | Exact | Auto (threshold only) | Auto (app policy) | Wrong auto-accept | ms |
|---|---|---|---|---|---|---|---|
| images/kl_plate_crop_kodungallur.jpg | KL47F7878 | KL47F7878 (valid, 0.9855, 1) | 1/1 | 1 | 1 | - | 5594.6 |
| images/kl_car_pink_patrol_kollam.jpg | KL01BY8401 | KL01BY8401 (valid, 0.9862, 2) | 1/1 | 1 | 1 | - | 1261.9 |
| images/kl_lorry_fire_engine_night.jpg | KL01BV4102 | KL01BV4102 (valid, 0.9999, 2) | 1/1 | 1 | 1 | - | 998.7 |
| images/kl_auto_two_line.jpg | KL07AA8514 | KL07AA8514 (valid, 0.9945, 2) | 1/1 | 1 | 1 | - | 1050.2 |
| images/kl_car_after_flood.jpg | KL03P9794 | KL03P9794IND (valid, 0.9984, 1) | 1/1 | 1 | 1 | - | 1488.0 |
| images/kl_car_two_line_old.jpg | KL11K432 | KL11K (invalid, 0.698, 0) | 0/1 | 0 | 0 | - | 1864.4 |
| images/kl_lorry_side_plate.jpg | KL54C892 | KL54C892 (valid, 0.9981, 2) | 1/1 | 1 | 1 | - | 752.3 |
| images/kl_jeep_painted_plate.jpg | KL14C1580 | no plate read | 0/1 | 0 | 0 | - | 311.7 |
| images/kl_taxi_ambassador_grille.jpg | KL06D827 | KL6D827 (valid, 1.0, 2) | 1/1 | 1 | 1 | - | 2090.7 |
| images/kl_ev_bus_green.jpg | (unlabelled) | KL01 (invalid, 0.9614, 0) | 0/0 | 0 | 0 | - | 803.0 |
| images/kl_street_temple_buses.jpg | KL07AS6100 | KL07AS6100 (valid, 0.9798, 4) | 1/1 | 1 | 1 | - | 2560.2 |
| images/kl_double_decker_bus.jpg | KL159051 | KL159051 (valid, 0.9993, 2) | 1/1 | 1 | 1 | - | 734.0 |
| images/ts_nexon_ev_green.jpg | TS08HM2223 | TS08HM2223 (valid, 0.9417, 1) | 1/1 | 1 | 0 | - | 1744.2 |
| images/jh_xuv400_ev_redacted.jpg | (unlabelled) | JH05DM (invalid, 0.9732, 0) | 0/0 | 0 | 0 | - | 1144.4 |
| images/pb_bullet_two_line.jpg | PB03W7632 | PB03W7632 (valid, 0.9936, 1) | 1/1 | 1 | 1 | - | 815.2 |
| images/ap_scooter_italic_two_line.jpg | AP05BV7917 | 9 (invalid, 1.0, 0) | 0/1 | 0 | 0 | - | 2600.6 |
| images/ka_bike_two_line_1991.jpg | KA29R8522 | KA29R8522 (valid, 0.9996, 1) | 1/1 | 1 | 1 | - | 2033.6 |
| images/gj_enfield_front.jpg | GJ01NC2394 | no plate read | 0/1 | 0 | 0 | - | 351.0 |
| images/ap_auto_painted_two_line.jpg | AP13V7951 | AP13V7951 (valid, 0.9932, 1) | 1/1 | 1 | 1 | - | 775.6 |
| images/dl_two_wheeler_crop_worn.jpg | DL02SN6252 | DL2SN625 (valid, 0.9219, 1) | 0/1 | 0 | 0 | DL02SN625 | 2688.6 |
| images/wb_ambassador_and_bus.jpg | WB04C3337, WB513398 | WB04C3337 (valid, 0.9838, 3); WB513398 (valid, 0.997, 2) | 2/2 | 2 | 2 | - | 4760.8 |
| images/tn_taxi_parking_two_cars.jpg | TN59AQ1515 | TN59AQ1515 (valid, 0.9611, 1); N116647 (invalid, 0.8139, 0); 3116647 (invalid, 0.6869, 0) | 1/1 | 1 | 0 | - | 3498.1 |
| images/wb_private_bus.jpg | WB19D2688 | WB19D2688 (valid, 0.9999, 2) | 1/1 | 1 | 1 | - | 970.6 |
| images/ap_van_junction.jpg | AP05TC3390 | AP5TC3390 (valid, 0.9915, 1) | 1/1 | 1 | 1 | - | 1306.7 |
| images/tn_tempo_van.jpg | TN09AV1872 | TN09AV1872 (valid, 0.9975, 2) | 1/1 | 1 | 1 | - | 1738.1 |
| images/ts_honda_jazz.jpg | TS02EH8889 | TS02EH8889IND (valid, 0.9884, 1) | 1/1 | 1 | 1 | - | 1219.1 |
| images/up_mercedes_rear_glare.jpg | UP78EY0099 | UP78EY0099 (valid, 0.9995, 1) | 1/1 | 1 | 1 | - | 1440.5 |
| images/dl_skoda_highway_angle.jpg | DL08CAK4510 | DL8CAK4510 (valid, 0.938, 2) | 1/1 | 1 | 1 | - | 1330.1 |
| images/wb_hsrp_closeup_angle.jpg | WB06F5977 | WB06F5977IND (valid, 0.9894, 1) | 1/1 | 1 | 1 | - | 2343.8 |
| images/bh_series_diagram.png | 21BH2345AA | 21BH2345AA (valid, 0.9999, 2) | 1/1 | 1 | 1 | - | 1503.0 |
