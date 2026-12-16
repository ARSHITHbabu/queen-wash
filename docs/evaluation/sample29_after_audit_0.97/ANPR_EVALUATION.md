# ANPR evaluation on the sample image set

Generated 2026-12-16T16:14:48.055266+00:00 by `scripts/evaluate_anpr.py` on Windows-11-10.0.26300-SP0 (CPU only).

> Small hand-labelled sanity set from Wikimedia Commons (labels transcribed by eye). Not a benchmark;
> not representative of Queen Wash camera angles. Re-run on site footage before go-live.

| Metric | Value |
|---|---|
| images evaluated | 30 |
| labelled images | 28 |
| expected plates | 29 |
| plate recall | 0.793 |
| auto accept recall | 0.793 |
| wrong auto accepts | 1 |
| min support | 2 |
| uncorroborated threshold | 0.97 |
| corroborated auto accept recall | 0.621 |
| wrong corroborated auto accepts | 0 |
| mean char accuracy | 0.838 |
| latency ms median | 2651.3 |
| latency ms p90 | 7733.7 |
| model load seconds | 3.82 |
| threshold | 0.85 |

## Per image

| Image | Expected | Read (valid, conf, support) | Exact | Auto (threshold only) | Auto (app policy) | Wrong auto-accept | ms |
|---|---|---|---|---|---|---|---|
| images/kl_plate_crop_kodungallur.jpg | KL47F7878 | KL47F7878 (valid, 0.9855, 1) | 1/1 | 1 | 1 | - | 9056.7 |
| images/kl_car_pink_patrol_kollam.jpg | KL01BY8401 | KL01BY8401 (valid, 0.9756, 2) | 1/1 | 1 | 1 | - | 2717.6 |
| images/kl_lorry_fire_engine_night.jpg | KL01BV4102 | KL01BV4102 (valid, 0.9999, 2); FC4433 (invalid, 0.3768, 0) | 1/1 | 1 | 1 | - | 5615.3 |
| images/kl_auto_two_line.jpg | KL07AA8514 | KL07AA8514 (valid, 0.9944, 2) | 1/1 | 1 | 1 | - | 1720.0 |
| images/kl_car_after_flood.jpg | KL03P9794 | IND (invalid, 0.9999, 0) | 0/1 | 0 | 0 | - | 3092.4 |
| images/kl_car_two_line_old.jpg | KL11K432 | no plate read | 0/1 | 0 | 0 | - | 1193.1 |
| images/kl_lorry_side_plate.jpg | KL54C892 | KL54C892 (valid, 0.9979, 2) | 1/1 | 1 | 0 | - | 1634.8 |
| images/kl_jeep_painted_plate.jpg | KL14C1580 | KL14C1580 (valid, 0.9003, 1); EP (invalid, 0.5221, 0) | 1/1 | 1 | 0 | - | 5687.3 |
| images/kl_taxi_ambassador_grille.jpg | KL06D827 | no plate read | 0/1 | 0 | 0 | - | 647.9 |
| images/kl_ev_bus_green.jpg | (unlabelled) | KL01 (invalid, 0.9652, 0) | 0/0 | 0 | 0 | - | 1879.8 |
| images/kl_street_temple_buses.jpg | KL07AS6100 | KL07AS6100 (valid, 0.9539, 2) | 1/1 | 1 | 1 | - | 9624.5 |
| images/kl_double_decker_bus.jpg | KL159051 | KL159051 (valid, 0.9995, 2) | 1/1 | 1 | 0 | - | 1841.4 |
| images/ts_nexon_ev_green.jpg | TS08HM2223 | TS08HM2223 (valid, 0.9771, 1) | 1/1 | 1 | 1 | - | 3396.2 |
| images/jh_xuv400_ev_redacted.jpg | (unlabelled) | JH05DM (invalid, 0.9762, 0) | 0/0 | 0 | 0 | - | 2927.4 |
| images/pb_bullet_two_line.jpg | PB03W7632 | PB03W7632 (valid, 0.9683, 1) | 1/1 | 1 | 0 | - | 2650.6 |
| images/ap_scooter_italic_two_line.jpg | AP05BV7917 | AP97771 (valid, 0.3614, 0) | 0/1 | 0 | 0 | - | 4347.6 |
| images/ka_bike_two_line_1991.jpg | KA29R8522 | KA29R8522 (valid, 0.9996, 1) | 1/1 | 1 | 1 | - | 3272.2 |
| images/gj_enfield_front.jpg | GJ01NC2394 | no plate read | 0/1 | 0 | 0 | - | 735.1 |
| images/ap_auto_painted_two_line.jpg | AP13V7951 | AP13V7951 (valid, 0.9952, 1) | 1/1 | 1 | 1 | - | 1562.2 |
| images/dl_two_wheeler_crop_worn.jpg | DL02SN6252 | DL2SN625 (valid, 0.9219, 1) | 0/1 | 0 | 0 | DL02SN625 | 3659.4 |
| images/wb_ambassador_and_bus.jpg | WB04C3337, WB513398 | WB04C3337 (valid, 0.9835, 2); DORNT (invalid, 0.3981, 0); WB513398 (valid, 0.9456, 1) | 2/2 | 2 | 1 | - | 9670.0 |
| images/tn_taxi_parking_two_cars.jpg | TN59AQ1515 | TN59AQ1515 (valid, 0.9965, 1); N11G647 (invalid, 0.8863, 0); N11C6472 (invalid, 0.8509, 0) | 1/1 | 1 | 1 | - | 7733.7 |
| images/wb_private_bus.jpg | WB19D2688 | WB19D2688 (valid, 0.9998, 2) | 1/1 | 1 | 1 | - | 1601.0 |
| images/ap_van_junction.jpg | AP05TC3390 | AP5TC3390 (valid, 0.9964, 1) | 1/1 | 1 | 1 | - | 2407.0 |
| images/tn_tempo_van.jpg | TN09AV1872 | TN09AV1872 (valid, 0.9873, 1) | 1/1 | 1 | 1 | - | 2652.0 |
| images/ts_honda_jazz.jpg | TS02EH8889 | TS02EH8889IND (valid, 0.9859, 1) | 1/1 | 1 | 1 | - | 2103.4 |
| images/up_mercedes_rear_glare.jpg | UP78EY0099 | UP78EY0099 (valid, 0.9997, 1) | 1/1 | 1 | 1 | - | 2004.1 |
| images/dl_skoda_highway_angle.jpg | DL08CAK4510 | DL8CAK4510 (valid, 0.9607, 3) | 1/1 | 1 | 1 | - | 2173.1 |
| images/wb_hsrp_closeup_angle.jpg | WB06F5977 | WB06F5977IND (valid, 0.9961, 1) | 1/1 | 1 | 1 | - | 2880.9 |
| images/bh_series_diagram.png | 21BH2345AA | 21BH2345AA (valid, 0.9999, 2) | 1/1 | 1 | 1 | - | 2286.3 |
