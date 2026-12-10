# Architecture snapshot

## scripts/
- scripts/catalog/build_catalog.py
    const: ROOT, OUT, SRC, DISK_MAX_ANGLE, BBOX, FAMILY_RULES
    def   family_of(key, desc)
    def   clean(s)
    def   guide_url(desc)
    def   main()
- scripts/companions/companion_selector.py
    const: PROJECTS_JSON, VALID_EXTS
    def   _list_images_under(root, limit_band)
    def   main()
- scripts/deploy/deploy-wallpaper.py
    const: _ROOT, PROJECTS_JSON_PATH, VIEWS_JSON_PATH, RUNTIME_CFG_PATH, ENV_STAGE_ONLY, ENV_CLEAN, ENV_HOLD_LAST, ENV_HOLD_MODE
    def   load_runtime_cfg()
    def   effective_opts(view_key, runtime_cfg)
    def   find_parent_dir_for_key(output_root, canonical_key)
    def   try_hardlink(src, dst)
    def   copy_or_link(src, dst, use_hardlink)
    def   stage_from_latest_run(parent_dir, fps, hold_last_sec, hold_mode)
    def   deploy_latest_frames(view_config, project_path_str, opts)
    def   main()
- scripts/deploy/enhanced_monitor_utils.py
    const: REPO_ROOT, DWPOS_CENTER, DWPOS_TILE, DWPOS_STRETCH, DWPOS_FIT, DWPOS_FILL, DWPOS_SPAN
    def   filter_monitors_by_role(monitors, role)
    def   _get_dw()
    def   get_monitor_info()
    def   get_image_orientation(image_path)
    def   assign_wallpapers_by_orientation(monitors, wallpaper_paths)
    def   set_wallpapers_with_orientation_awareness(wallpaper_paths, scale_mode, monitors)
- scripts/deploy/list_monitors.py
    def   main()
- scripts/deploy/monitor_roles.py
    def   load_monitor_roles(config_path)
    def   get_live_monitor_index(config)
    def   get_static_monitor_indices(config)
    def   assign_role_to_new_monitor(monitor_index, config_path)
    def   update_monitor_roles(new_roles, config_path)
- scripts/deploy/set_static_wallpapers.py
    const: _ROOT
    def   set_wallpapers_for_monitors(paths, scale_mode)
    def   time_band_now()
- scripts/display/confirm_display.py
    const: ROOT, OUT, STATE, WE_CONFIG, VIEW, MONITOR, TIMEOUT
    def   norm(p)
    def   atomic_write(path, text)
    def   load_state()
    def   observed(cfg)
    def   slot_of(path)
    def   main()
- scripts/display/display_tick.py
    const: ROOT, FLAG, PREPARED, PROGRAM_DIR, PROGRAM_STATE, LOCK, PROD_VIEW, PROD_POINTER, PROD_STATE, PLANNER_STATE, CATALOG, LIVE_FOCUS, LOG, WE_EXE, WE_CONFIG, STALE_MIN, CONFIRM_TIMEOUT, HISTORY_DAYS, COMPLETE_FRACTION
    def   satellite_surface()
    def   log(msg)
    def   norm(p)
    def   slot_of(p)
    def   we_showing(monitor)
    def   pick(prep, now)
    def   appearance_id(prep, item)
    def   record_production(target, now)
    def   record_seen(target, item, prep, now)
    def   maybe_complete(item, prep, now, dry)
    def   switch(target, monitor)
    def   tick(now, dry)
    def   main()
- scripts/display/surfaces.py
    const: ROOT, SURFACES, LAYOUTS
    def   orientation(width, height)
    def   load_surfaces(path)
    def   surface(inv, sid)
    def   allocate(scene, inv, recent)
- scripts/display/tests/__init__.py
- scripts/display/tests/test_surfaces.py
    const: SCENE
    def   inv()
- scripts/events/ingest_events.py
    const: ROOT, OUT, NHC_URL, EONET_URL, KEEP, EONET_TYPES, NHC_CLASS
    def   fetch(url, timeout)
    def   parse_time(s)
    def   km(lat1, lon1, lat2, lon2)
    def   normalize_nhc(payload, now)
    def   normalize_eonet(payload, now)
    def   merge(nhc, eonet, keep)
    def   main()
- scripts/events/tests/__init__.py
- scripts/events/tests/test_events.py
    const: HERE, NOW, NHC, EONET
- scripts/feedback/static_image_feedback.py
    def   prompt_for_feedback(image_path, expected_time, current_location, enable_preference)
- scripts/fetch/working_fetcher.py
    const: _ROOT, VIEWS_JSON_PATH
    def   select_dropdown_option(page, button_id, option_text)
    def   perform_download_with_timestamp(page, base_output_dir)
    def   run_task(view)
    def   main()
- scripts/ingest/ingest_processor.py
    const: ROOT, CFG, STATIC_ROOT, INBOX, QUAR, LEDGER, GAZ, IMG_EXT, MIN_DIM
    def   solar_altitude(lat, lon, dt_utc)
    def   band_from_solar(lat, lon, dt_utc)
    def   _to_deg(v, ref)
    def   read_exif(path)
    def   load_gazetteer()
    def   gazetteer_match(fname, gaz)
    def   sha256(path)
    def   quarantine(path, reason, dry)
    def   main()
- scripts/maintenance/storage_janitor.py
    const: REPO_ROOT, TS_RE
    def   dir_size(p)
    def   main()
- scripts/metadata/embed_geo_from_csv.py
    const: FILENAME_CANDIDATES, FILE_AND_BAND_RE, TIME_BAND_NORMALIZE
    def   to_rational(num)
    def   deg_to_dms_rationals(deg)
    def   lon_to_dms_rationals(lon)
    def   write_exif_gps(jpeg_path, lat, lon, place, backup)
    def   pick_filename_key(fieldnames)
    def   split_path_and_band(raw)
    def   join_under_root(root, rel)
    def   main()
- scripts/metadata/geo_sidecar_from_filename.py
    const: STATIC_ROOT, PLACES_CSV, IGNORE_TOKENS, SEP_RE, PAREN_RE
    def   write_gps_exif_jpeg(jpeg_path, lat, lon)
    def   normalize(s)
    def   extract_place_candidate(name)
    def   load_places(csv_path)
    def   lookup_place(name, places)
    def   time_band_from_folder(path)
    def   main()
- scripts/metadata/regen_places_from_filenames.py
    const: OUTPUT_CSV, CUSTOM_PLACES_CSV, CACHE_PATH, VALID_EXTS, NON_PLACE_TOKENS, LEVEL_PRIORITY, SEP_RE
    def   strip_accents(s)
    def   canonical(s)
    def   tokens_from_basename(name)
    def   level_of(key)
    def   best_match_among(cands, gaz)
    def   extract_candidates(file_basename)
    def   fetch_url(url, headers, timeout)
    def   geocode_nominatim(q, sleep)
    def   load_custom()
    def   band_from_parent(path)
    def   main()
- scripts/planner/observation_from_manifest.py
    const: ROOT, CFG, CAT, SEQ
    def   frame_time(name)
    def   resolve(view_key)
    def   newest_sequence(view_key, not_before_local)
    def   build_observation(view_key, ts)
- scripts/planner/plan_hour.py
    const: ROOT, EXPLORE_PREFS, EVENT_PRODUCTS
    def   load_inputs(state_path)
    def   solar_altitude(lat, lon, dt_utc)
    def   illum(lat, lon, now)
    def   gc_deg(lat1, lon1, lat2, lon2)
    def   fp_center(fp)
    def   fp_corners(fp)
    def   sample_points(fp)
    def   illum_samples(fp, now)
    def   fp_illum(fp, now)
    def   terminator_in(fp, now)
    def   covers(fp, lat, lon, margin_deg)
    def   failed_recently(state, key, now, hours)
    def   hours_since(state, kind, key, now, cap)
    def   region_of(cfg, fp)
    def   recently(state, kind, key, now, hours)
    def   product_ok(sat, seck, pk, region_illum)
    def   spec(cat, cfg, sk, seck, pk, frames, step_min)
    def   caption_from_product(cat, sk, pk, why, claim, lesson)
    def   home_candidates(cat, cfg, state, now)
    def   lesson_candidates(cat, cfg, lessons, state, now, home_sk, home_seck)
    def   event_candidates(cat, cfg, state, now)
    def   exploration_candidates(cat, cfg, state, now, exclude_sat)
    def   reconcile(items, hour_minutes, min_item)
    def   plan(now, cfg, cat, lessons, state)
    def   render_md(prop)
    def   main()
- scripts/planner/prepare_program.py
    const: ROOT, CFG, OUT, PREP
    def   render(view_key, seq_dir, fps)
    def   main()
- scripts/planner/tests/__init__.py
- scripts/planner/tests/test_anchor.py
    const: NOW
    def   _plan(anchor)
- scripts/planner/tests/test_covers.py
    const: APPROX, EXACT
- scripts/planner/tests/test_fetch_health.py
    const: NOW
    def   _plan(failures)
    def   _picked(prop)
- scripts/planner/tests/test_plan_hour.py
    const: ROOT, NIGHT, DAY
- scripts/planner/tests/test_region.py
    const: NOW
    def   _inputs()
    def   _plan(displayed)
    def   _picked(prop)
- scripts/planner/validate.py
    const: ROOT, S
- scripts/render/make_mp4.py
    const: ROOT, CANVAS_VF, SLOTTED, STATE
    def   _atomic_write(path, text)
    def   _load_state()
    def   _prepare(view, tmp)
- scripts/render/png_to_mp4_converter.py
    def   load_runtime_config(runtime_path)
    def   get_view_settings(view_key, runtime_config, default_fps, default_freeze)
    def   load_views_config(config_path)
    def   main()
- scripts/render/slots.py
    const: CANVAS_VF
    def   atomic_write(path, text)
    def   load_state(path)
    def   program_lock(lock_path, owner, wait_s, stale_s)
    def   place(view, tmp, out_dir, state_path)
- scripts/render/wallpaper_daemon_reference.py
    const: CHECK_INTERVAL
    def   set_static_wallpaper(image_path)
    def   restore_wallpaper_engine()
    def   is_deploy_running()
    def   pick_random_static()
    def   daemon_loop()
- scripts/wallpaper_manager.py
    const: _REPO_ROOT, STATIC_IMAGE_ROOT, TIME_BANDS
    def   _static_root()
    def   get_current_time_band()
    def   load_geotag_sidecar(image_path)
    def   filter_by_footprint(images, center_lat, center_lon, max_angle_deg, min_keep)
    def   filter_by_geo(images, lat_range, lon_range)
    def   get_images_for_time(time_band)
    def   select_wallpapers_by_orientation(monitors, all_images, geo_filter)
    def   main()

## config/
- config/__pycache__/  (1 files)
- config_loader.py  2105 bytes
- config_local.json  487 bytes  keys: output_base_dir, static_dir, logs_dir, wallpaper_engine_path, steam_protocol, deploy_script_name, homepage_url
- fetch_health.json  5262 bytes  keys: failures
- config/lessons/  (3 files)
- places_seed_geocoded.csv  366348 bytes
- planner_state.json  173717 bytes  keys: displayed, completed_lessons
- program.enabled  0 bytes
- projects.json  661 bytes
- rammb_catalog.json  378311 bytes  keys: fetched_at, source, satellites
- rammb_catalog.last_good.json  378311 bytes  keys: fetched_at, source, satellites
- rammb_catalog_source.js  450064 bytes
- runtime_config.json  2162 bytes  keys: defaults, monitor_roles, views, paths, storage, live_view_footprint, home, planner
- sat_selector.json  638 bytes  [unparsed]
- scheduler.enabled  0 bytes
- config/schemas/  (3 files)
- surfaces.json  686 bytes  keys: surfaces, satellite_surface
- views_config.json  607 bytes
- views_config.proposed.json  425 bytes

## tools/
- deploy_only.ps1
- fetch_only.ps1
- fetch_then_deploy.bat
- refresh_we.ps1
- run_fetch_deploy.ps1
- run_ingest.bat
- run_satellite_cycle.bat
- run_statics.bat
- select_sat_view.ps1

## git
$ git rev-parse --abbrev-ref HEAD
feature/intelligent-wallpaper-system

$ git log --oneline -12
220cad0 event slot: among covering sectors prefer the one the event sits nearest the center of, detail first then offset, so overlapping CONUS boxes stop winning by dictionary order
71b6201 covers(): inset footprints the catalog marks approx, so events near a hand-estimated edge resolve to the disk that actually sees them
fb1f37f Event Feed v1 (3/3): ingest runs before planning each cycle; tick records the displayed event in history
7c26fd4 Event Feed v1 (2/3): planner event slot reads the feed, resolves each event to a covering sector and type-appropriate product, caption carries the feed headline
01ebd5f Event Feed v1 (1/3): NHC + EONET ingest into proposals/events/latest.json, normalized, deduped, severity-ranked
bbf2e19 Scene/surface boundary: config/surfaces.json inventory from real screens, allocator maps one_satellite onto N surfaces (pinned to the portrait surface for now), tick takes its WE monitor from the allocator; satellite_compare/story declared only
a76c353 Normal mode: recency-scored exploration plus geographic regions from footprints (config bands), region history recorded by the tick, west_coast_epac weight scales recency; anchor unchanged; region tests
8de9218 Fetch health: prepare records fetch failures to config/fetch_health.json (7-day window); planner makes recently-failed exploration candidates ineligible for 24h and skips hourly-only products (title stopgap until per-product cadence)
3875604 Globe anchor: planner.anchor fixes GOES-19 full-disk GeoColor as home; home split into opening segment + return_minutes, which prepare expands into a trailing home_return (one fetch/render); tests count return minutes, new anchor tests
ef445a9 Stage 2: display_tick plays the prepared program on monitor 2 (WE read-back before recording, hold on missing/unconfirmed, production fallback when stale); program lock between prepare and tick; appearance IDs, seen vs completed (80% of allocation); batch yields WE control while config\scheduler.enabled exists; planner_state untracked
0c24132 Program renders: portrait canvas + A/B slots via shared scripts/render/slots.py; prepared records carry exact slot path; program state records prepared only
dfe8bcb Stage 1 wired: program stage (plan --apply, fetch proposed, prepare/render to wallpapers/program) runs after display confirm behind config\program.enabled; ignore runtime proposals/prepared/program outputs

$ git status --short
?? config/fetch_health.json
