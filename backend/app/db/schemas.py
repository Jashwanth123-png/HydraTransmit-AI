"""MongoDB $jsonSchema validators and index definitions for all 11 collections."""

from pymongo import ASCENDING, DESCENDING, GEOSPHERE, IndexModel

REQUIRED_COLLECTIONS: tuple[str, ...] = (
    "cities",
    "stops",
    "routes",
    "schedules",
    "fares",
    "transfers",
    "ticketing_info",
    "journeys",
    "checklists",
    "reminders",
    "feedback",
    "users",
    "disruptions",
    "notifications",
)

COLLECTION_VALIDATORS: dict[str, dict] = {
    "cities": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["city_id", "name", "country", "currency", "timezone", "data_disclaimer", "is_sample_data"],
            "properties": {
                "city_id": {"bsonType": "string", "minLength": 2},
                "name": {"bsonType": "string", "minLength": 2},
                "state": {"bsonType": "string"},
                "country": {"bsonType": "string"},
                "currency": {"bsonType": "string"},
                "timezone": {"bsonType": "string"},
                "center": {
                    "bsonType": "object",
                    "required": ["lat", "lng"],
                    "properties": {
                        "lat": {"bsonType": "number"},
                        "lng": {"bsonType": "number"},
                    },
                },
                "supported_modes": {"bsonType": "array", "items": {"bsonType": "string"}},
                "supported_languages": {"bsonType": "array", "items": {"bsonType": "string"}},
                "data_disclaimer": {"bsonType": "string"},
                "is_sample_data": {"bsonType": "bool"},
                "source_format": {"bsonType": "string"},
                "updated_at": {"bsonType": ["date", "string"]},
            },
        }
    },
    "stops": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["stop_id", "city_id", "name", "modes", "location", "is_sample_data"],
            "properties": {
                "stop_id": {"bsonType": "string", "minLength": 2},
                "city_id": {"bsonType": "string", "minLength": 2},
                "name": {"bsonType": "string", "minLength": 2},
                "name_te": {"bsonType": "string"},
                "name_hi": {"bsonType": "string"},
                "aliases": {"bsonType": "array", "items": {"bsonType": "string"}},
                "modes": {"bsonType": "array", "minItems": 1, "items": {"enum": ["metro", "bus", "mmts", "train", "walk"]}},
                "zone": {"bsonType": "string"},
                "landmark": {"bsonType": "string"},
                "is_interchange": {"bsonType": "bool"},
                "accessible": {"bsonType": "bool"},
                "location": {
                    "bsonType": "object",
                    "required": ["type", "coordinates"],
                    "properties": {
                        "type": {"enum": ["Point"]},
                        "coordinates": {
                            "bsonType": "array",
                            "minItems": 2,
                            "maxItems": 2,
                            "items": {"bsonType": "number"},
                        },
                    },
                },
                "is_sample_data": {"bsonType": "bool"},
                "updated_at": {"bsonType": ["date", "string"]},
            },
        }
    },
    "routes": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["route_id", "city_id", "name", "mode", "line_code", "color", "stop_ids", "active", "is_sample_data"],
            "properties": {
                "route_id": {"bsonType": "string", "minLength": 2},
                "city_id": {"bsonType": "string", "minLength": 2},
                "name": {"bsonType": "string", "minLength": 2},
                "name_te": {"bsonType": "string"},
                "name_hi": {"bsonType": "string"},
                "mode": {"enum": ["metro", "bus", "mmts", "train", "walk"]},
                "line_code": {"bsonType": "string"},
                "operator": {"bsonType": "string"},
                "color": {"bsonType": "string"},
                "stop_ids": {"bsonType": "array", "minItems": 2, "items": {"bsonType": "string"}},
                "bidirectional": {"bsonType": "bool"},
                "active": {"bsonType": "bool"},
                "notes": {"bsonType": "string"},
                "is_sample_data": {"bsonType": "bool"},
                "updated_at": {"bsonType": ["date", "string"]},
            },
        }
    },
    "schedules": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": [
                "schedule_id",
                "city_id",
                "route_id",
                "headway_mins",
                "first_departure",
                "last_departure",
                "segment_times_mins",
                "is_sample_data",
            ],
            "properties": {
                "schedule_id": {"bsonType": "string", "minLength": 2},
                "city_id": {"bsonType": "string", "minLength": 2},
                "route_id": {"bsonType": "string", "minLength": 2},
                "headway_mins": {"bsonType": "number", "minimum": 1},
                "first_departure": {"bsonType": "string"},
                "last_departure": {"bsonType": "string"},
                "service_days": {"bsonType": "array", "items": {"bsonType": "string"}},
                "segment_times_mins": {"bsonType": "array", "minItems": 1, "items": {"bsonType": "number", "minimum": 1}},
                "is_sample_data": {"bsonType": "bool"},
                "updated_at": {"bsonType": ["date", "string"]},
            },
        }
    },
    "fares": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["fare_id", "city_id", "mode", "pricing_model", "currency", "slabs", "is_sample_data"],
            "properties": {
                "fare_id": {"bsonType": "string", "minLength": 2},
                "city_id": {"bsonType": "string", "minLength": 2},
                "mode": {"enum": ["metro", "bus", "mmts", "train", "walk"]},
                "route_id": {"bsonType": ["string", "null"]},
                "pricing_model": {"enum": ["station_slab", "stage_slab", "flat_route", "free"]},
                "currency": {"bsonType": "string"},
                "slabs": {
                    "bsonType": "array",
                    "minItems": 1,
                    "items": {
                        "bsonType": "object",
                        "required": ["min_units", "max_units", "fare"],
                        "properties": {
                            "min_units": {"bsonType": "number", "minimum": 0},
                            "max_units": {"bsonType": "number", "minimum": 0},
                            "fare": {"bsonType": "number", "minimum": 0},
                        },
                    },
                },
                "smart_card_discount_pct": {"bsonType": "number", "minimum": 0, "maximum": 100},
                "notes": {"bsonType": "string"},
                "is_sample_data": {"bsonType": "bool"},
                "updated_at": {"bsonType": ["date", "string"]},
            },
        }
    },
    "transfers": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": [
                "transfer_id",
                "city_id",
                "from_stop_id",
                "to_stop_id",
                "walk_mins",
                "distance_m",
                "is_paid_area_interchange",
                "is_sample_data",
            ],
            "properties": {
                "transfer_id": {"bsonType": "string", "minLength": 2},
                "city_id": {"bsonType": "string", "minLength": 2},
                "from_stop_id": {"bsonType": "string", "minLength": 2},
                "to_stop_id": {"bsonType": "string", "minLength": 2},
                "walk_mins": {"bsonType": "number", "minimum": 1},
                "distance_m": {"bsonType": "number", "minimum": 0},
                "is_paid_area_interchange": {"bsonType": "bool"},
                "bidirectional": {"bsonType": "bool"},
                "notes": {"bsonType": "string"},
                "is_sample_data": {"bsonType": "bool"},
                "updated_at": {"bsonType": ["date", "string"]},
            },
        }
    },
    "ticketing_info": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["ticket_info_id", "city_id", "mode", "title", "steps", "channels", "is_sample_data"],
            "properties": {
                "ticket_info_id": {"bsonType": "string", "minLength": 2},
                "city_id": {"bsonType": "string", "minLength": 2},
                "mode": {"enum": ["metro", "bus", "mmts", "train", "walk", "general"]},
                "title": {"bsonType": "string"},
                "title_te": {"bsonType": "string"},
                "title_hi": {"bsonType": "string"},
                "summary": {"bsonType": "string"},
                "summary_te": {"bsonType": "string"},
                "summary_hi": {"bsonType": "string"},
                "steps": {"bsonType": "array", "minItems": 1, "items": {"bsonType": "string"}},
                "steps_te": {"bsonType": "array", "items": {"bsonType": "string"}},
                "steps_hi": {"bsonType": "array", "items": {"bsonType": "string"}},
                "channels": {"bsonType": "array", "items": {"bsonType": "string"}},
                "tips": {"bsonType": "array", "items": {"bsonType": "string"}},
                "is_sample_data": {"bsonType": "bool"},
                "updated_at": {"bsonType": ["date", "string"]},
            },
        }
    },
    "journeys": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["journey_id", "anon_user_id", "city_id", "from_stop_id", "to_stop_id", "selected_route", "created_at"],
            "properties": {
                "journey_id": {"bsonType": "string", "minLength": 4},
                "anon_user_id": {"bsonType": "string", "minLength": 8},
                "city_id": {"bsonType": "string"},
                "from_stop_id": {"bsonType": "string"},
                "from_name": {"bsonType": "string"},
                "to_stop_id": {"bsonType": "string"},
                "to_name": {"bsonType": "string"},
                "preferences": {"bsonType": "object"},
                "selected_route": {"bsonType": "object"},
                "label": {"bsonType": "string"},
                "departure_at": {"bsonType": ["string", "null"]},
                "auto_remind": {"bsonType": "bool"},
                "remind_10m_enabled": {"bsonType": "bool"},
                "created_at": {"bsonType": ["date", "string"]},
            },
        }
    },
    "checklists": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["checklist_id", "anon_user_id", "title", "items", "updated_at"],
            "properties": {
                "checklist_id": {"bsonType": "string", "minLength": 4},
                "anon_user_id": {"bsonType": "string", "minLength": 8},
                "journey_id": {"bsonType": ["string", "null"]},
                "title": {"bsonType": "string", "minLength": 1},
                "items": {
                    "bsonType": "array",
                    "items": {
                        "bsonType": "object",
                        "required": ["item_id", "text", "done"],
                        "properties": {
                            "item_id": {"bsonType": "string"},
                            "text": {"bsonType": "string"},
                            "done": {"bsonType": "bool"},
                            "category": {"bsonType": "string"},
                        },
                    },
                },
                "created_at": {"bsonType": ["date", "string"]},
                "updated_at": {"bsonType": ["date", "string"]},
            },
        }
    },
    "reminders": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["reminder_id", "anon_user_id", "title", "remind_at", "completed", "created_at"],
            "properties": {
                "reminder_id": {"bsonType": "string", "minLength": 4},
                "anon_user_id": {"bsonType": "string", "minLength": 8},
                "journey_id": {"bsonType": ["string", "null"]},
                "title": {"bsonType": "string", "minLength": 1},
                "notes": {"bsonType": "string"},
                "remind_at": {"bsonType": ["date", "string"]},
                "completed": {"bsonType": "bool"},
                "journey_id": {"bsonType": ["string", "null"]},
                "offset_mins": {"bsonType": ["int", "double", "null"]},
                "departure_at": {"bsonType": ["string", "null"]},
                "status": {"enum": ["scheduled", "sent", "completed", "cancelled", "expired"]},
                "sent_at": {"bsonType": ["date", "string", "null"]},
                "kind": {"enum": ["manual", "auto_30m", "auto_10m"]},
                "created_at": {"bsonType": ["date", "string"]},
            },
        }
    },
    "feedback": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["feedback_id", "anon_user_id", "target_type", "rating", "comment", "created_at"],
            "properties": {
                "feedback_id": {"bsonType": "string", "minLength": 4},
                "anon_user_id": {"bsonType": "string", "minLength": 8},
                "target_type": {"enum": ["route", "stop", "ticketing", "app", "other"]},
                "target_id": {"bsonType": ["string", "null"]},
                "rating": {"bsonType": "number", "minimum": 1, "maximum": 5},
                "comment": {"bsonType": "string", "minLength": 2, "maxLength": 1000},
                "status": {"enum": ["open", "reviewed", "resolved"]},
                "created_at": {"bsonType": ["date", "string"]},
            },
        }
    },
    "users": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["user_id", "email", "name", "password_hash", "created_at"],
            "properties": {
                "user_id": {"bsonType": "string", "minLength": 8},
                "email": {"bsonType": "string", "minLength": 5},
                "name": {"bsonType": "string", "minLength": 2},
                "password_hash": {"bsonType": "string", "minLength": 16},
                "preferred_language": {"enum": ["en", "te", "hi"]},
                "email_verified": {"bsonType": "bool"},
                "email_notifications_enabled": {"bsonType": "bool"},
                "otp_hash": {"bsonType": ["string", "null"]},
                "otp_expiry": {"bsonType": ["string", "null"]},
                "otp_attempts": {"bsonType": "int"},
                "last_otp_sent_at": {"bsonType": ["string", "null"]},
                "created_at": {"bsonType": ["date", "string"]},
                "updated_at": {"bsonType": ["date", "string"]},
            },
        }
    },
    "disruptions": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["disruption_id", "title", "description", "source_type", "severity", "active", "created_at"],
            "properties": {
                "disruption_id": {"bsonType": "string", "minLength": 4},
                "title": {"bsonType": "string", "minLength": 3},
                "description": {"bsonType": "string", "minLength": 3},
                "source_type": {"enum": ["admin_notice", "verified_feed", "simulated"]},
                "severity": {"enum": ["low", "medium", "high", "critical"]},
                "affected_modes": {"bsonType": "array", "items": {"bsonType": "string"}},
                "affected_route_ids": {"bsonType": "array", "items": {"bsonType": "string"}},
                "affected_stop_ids": {"bsonType": "array", "items": {"bsonType": "string"}},
                "expected_impact": {"bsonType": ["string", "null"]},
                "active": {"bsonType": "bool"},
                "starts_at": {"bsonType": ["string", "null"]},
                "ends_at": {"bsonType": ["string", "null"]},
                "created_by": {"bsonType": ["string", "null"]},
                "created_at": {"bsonType": ["date", "string"]},
                "updated_at": {"bsonType": ["date", "string"]},
            },
        }
    },
    "notifications": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["notification_id", "user_id", "type", "title", "message", "read", "created_at"],
            "properties": {
                "notification_id": {"bsonType": "string", "minLength": 4},
                "user_id": {"bsonType": "string", "minLength": 4},
                "type": {"enum": ["reminder", "disruption", "system"]},
                "title": {"bsonType": "string", "minLength": 1},
                "message": {"bsonType": "string", "minLength": 1},
                "read": {"bsonType": "bool"},
                "journey_id": {"bsonType": ["string", "null"]},
                "disruption_id": {"bsonType": ["string", "null"]},
                "reminder_id": {"bsonType": ["string", "null"]},
                "dedup_key": {"bsonType": ["string", "null"]},
                "alternative_route": {"bsonType": ["object", "null"]},
                "extra_time_mins": {"bsonType": ["int", "double", "null"]},
                "extra_fare_inr": {"bsonType": ["int", "double", "null"]},
                "email_sent": {"bsonType": "bool"},
                "created_at": {"bsonType": ["date", "string"]},
                "read_at": {"bsonType": ["date", "string", "null"]},
            },
        }
    },
}

COLLECTION_INDEXES: dict[str, list[IndexModel]] = {
    "cities": [
        IndexModel([("city_id", ASCENDING)], unique=True, name="uq_city_id"),
    ],
    "stops": [
        IndexModel([("stop_id", ASCENDING)], unique=True, name="uq_stop_id"),
        IndexModel([("location", GEOSPHERE)], name="geo_stop_location"),
        IndexModel([("city_id", ASCENDING), ("name", ASCENDING)], name="idx_city_stop_name"),
        IndexModel([("modes", ASCENDING)], name="idx_stop_modes"),
        IndexModel([("aliases", ASCENDING)], name="idx_stop_aliases"),
    ],
    "routes": [
        IndexModel([("route_id", ASCENDING)], unique=True, name="uq_route_id"),
        IndexModel([("city_id", ASCENDING), ("mode", ASCENDING), ("active", ASCENDING)], name="idx_city_mode_active"),
        IndexModel([("stop_ids", ASCENDING)], name="idx_route_stop_ids"),
    ],
    "schedules": [
        IndexModel([("schedule_id", ASCENDING)], unique=True, name="uq_schedule_id"),
        IndexModel([("route_id", ASCENDING)], name="idx_schedule_route"),
    ],
    "fares": [
        IndexModel([("fare_id", ASCENDING)], unique=True, name="uq_fare_id"),
        IndexModel([("city_id", ASCENDING), ("mode", ASCENDING)], name="idx_fare_city_mode"),
    ],
    "transfers": [
        IndexModel([("transfer_id", ASCENDING)], unique=True, name="uq_transfer_id"),
        IndexModel([("from_stop_id", ASCENDING), ("to_stop_id", ASCENDING)], name="idx_transfer_pair"),
    ],
    "ticketing_info": [
        IndexModel([("ticket_info_id", ASCENDING)], unique=True, name="uq_ticket_info_id"),
        IndexModel([("city_id", ASCENDING), ("mode", ASCENDING)], name="idx_ticketing_city_mode"),
    ],
    "journeys": [
        IndexModel([("journey_id", ASCENDING)], unique=True, name="uq_journey_id"),
        IndexModel([("anon_user_id", ASCENDING), ("created_at", DESCENDING)], name="idx_journey_user_recent"),
    ],
    "checklists": [
        IndexModel([("checklist_id", ASCENDING)], unique=True, name="uq_checklist_id"),
        IndexModel([("anon_user_id", ASCENDING), ("updated_at", DESCENDING)], name="idx_checklist_user"),
    ],
    "reminders": [
        IndexModel([("reminder_id", ASCENDING)], unique=True, name="uq_reminder_id"),
        IndexModel([("anon_user_id", ASCENDING), ("remind_at", ASCENDING)], name="idx_reminder_user_due"),
    ],
    "feedback": [
        IndexModel([("feedback_id", ASCENDING)], unique=True, name="uq_feedback_id"),
        IndexModel([("created_at", DESCENDING)], name="idx_feedback_recent"),
        IndexModel([("target_type", ASCENDING), ("target_id", ASCENDING)], name="idx_feedback_target"),
    ],
    "users": [
        IndexModel([("user_id", ASCENDING)], unique=True, name="uq_user_id"),
        IndexModel([("email", ASCENDING)], unique=True, name="uq_user_email"),
        IndexModel([("email_verified", ASCENDING), ("created_at", ASCENDING)], name="idx_user_verified_created"),
    ],
    "disruptions": [
        IndexModel([("disruption_id", ASCENDING)], unique=True, name="uq_disruption_id"),
        IndexModel([("active", ASCENDING), ("created_at", DESCENDING)], name="idx_disruption_active"),
    ],
    "notifications": [
        IndexModel([("notification_id", ASCENDING)], unique=True, name="uq_notification_id"),
        IndexModel([("user_id", ASCENDING), ("read", ASCENDING), ("created_at", DESCENDING)], name="idx_notification_user"),
        IndexModel([("dedup_key", ASCENDING)], name="idx_notification_dedup"),
    ],
}
