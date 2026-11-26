"""
SpecProbe Evaluation Benchmark Specs
5 diverse OpenAPI 3.0 / 3.1 specifications spanning e-commerce, billing,
user management, IoT telemetry, and hospitality reservations.
"""

from typing import Any

# Spec 1: Demo Store Inventory API
DEMO_STORE_SPEC: dict[str, Any] = {
    "openapi": "3.0.3",
    "info": {"title": "Store Inventory API", "version": "1.1.0"},
    "servers": [{"url": "http://127.0.0.1:8000"}],
    "paths": {
        "/api/items": {
            "get": {
                "summary": "Query items",
                "parameters": [
                    {"name": "category", "in": "query", "schema": {"type": "string"}},
                    {"name": "page", "in": "query", "schema": {"type": "integer", "minimum": 1}},
                ],
                "responses": {"200": {"description": "OK"}},
            },
            "post": {
                "summary": "Create item",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["sku", "price"],
                                "properties": {
                                    "sku": {"type": "string"},
                                    "price": {"type": "number", "minimum": 0.01},
                                    "in_stock": {"type": "boolean"},
                                },
                            }
                        }
                    },
                },
                "responses": {"201": {"description": "Created"}},
            },
        }
    },
}

# Spec 2: Auth & Billing Subscription API
BILLING_SPEC: dict[str, Any] = {
    "openapi": "3.0.3",
    "info": {"title": "Billing & Subscriptions API", "version": "2.0.0"},
    "servers": [{"url": "https://api.billing-service.internal"}],
    "paths": {
        "/v1/subscriptions": {
            "post": {
                "summary": "Create customer subscription",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["customer_id", "plan_code"],
                                "properties": {
                                    "customer_id": {"type": "string"},
                                    "plan_code": {"type": "string"},
                                    "auto_renew": {"type": "boolean"},
                                    "discount_code": {"type": "string"},
                                },
                            }
                        }
                    },
                },
                "responses": {"200": {"description": "Success"}},
            }
        },
        "/v1/invoices/{invoice_id}/pay": {
            "post": {
                "summary": "Pay invoice",
                "parameters": [
                    {"name": "invoice_id", "in": "path", "required": True, "schema": {"type": "string"}}
                ],
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["payment_token", "amount"],
                                "properties": {
                                    "payment_token": {"type": "string"},
                                    "amount": {"type": "number", "minimum": 0.50},
                                },
                            }
                        }
                    },
                },
                "responses": {"200": {"description": "Paid"}},
            }
        },
    },
}

# Spec 3: Identity & User Management API
USER_MGMT_SPEC: dict[str, Any] = {
    "openapi": "3.1.0",
    "info": {"title": "User Identity Service", "version": "3.0.1"},
    "servers": [{"url": "https://identity.company.org"}],
    "paths": {
        "/users": {
            "get": {
                "summary": "Search users",
                "parameters": [
                    {"name": "email", "in": "query", "schema": {"type": "string"}},
                    {"name": "role", "in": "query", "schema": {"type": "string", "enum": ["admin", "member", "guest"]}},
                ],
                "responses": {"200": {"description": "Users list"}},
            },
            "post": {
                "summary": "Register new user",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["username", "email", "password"],
                                "properties": {
                                    "username": {"type": "string", "minLength": 3},
                                    "email": {"type": "string", "format": "email"},
                                    "password": {"type": "string", "minLength": 8},
                                    "age": {"type": "integer", "minimum": 13},
                                },
                            }
                        }
                    },
                },
                "responses": {"201": {"description": "Registered"}},
            },
        }
    },
}

# Spec 4: IoT Telemetry & Sensor Stream API
IOT_TELEMETRY_SPEC: dict[str, Any] = {
    "openapi": "3.0.3",
    "info": {"title": "IoT Edge Telemetry Ingestion", "version": "1.0.0"},
    "paths": {
        "/devices/{device_id}/telemetry": {
            "post": {
                "summary": "Ingest device telemetry readings",
                "parameters": [
                    {"name": "device_id", "in": "path", "required": True, "schema": {"type": "string"}}
                ],
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["timestamp", "temperature", "humidity"],
                                "properties": {
                                    "timestamp": {"type": "integer"},
                                    "temperature": {"type": "number", "minimum": -50.0, "maximum": 120.0},
                                    "humidity": {"type": "number", "minimum": 0.0, "maximum": 100.0},
                                    "battery_level": {"type": "integer", "minimum": 0, "maximum": 100},
                                },
                            }
                        }
                    },
                },
                "responses": {"202": {"description": "Accepted"}},
            }
        }
    },
}

# Spec 5: Hotel & Hospitality Reservation API
HOSPITALITY_SPEC: dict[str, Any] = {
    "openapi": "3.0.3",
    "info": {"title": "Hospitality Booking API", "version": "1.4.0"},
    "paths": {
        "/bookings": {
            "post": {
                "summary": "Reserve hotel room",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["room_id", "check_in", "check_out", "guest_count"],
                                "properties": {
                                    "room_id": {"type": "integer"},
                                    "check_in": {"type": "string", "format": "date"},
                                    "check_out": {"type": "string", "format": "date"},
                                    "guest_count": {"type": "integer", "minimum": 1, "maximum": 10},
                                },
                            }
                        }
                    },
                },
                "responses": {"201": {"description": "Booked"}},
            }
        },
        "/bookings/{booking_id}": {
            "delete": {
                "summary": "Cancel booking",
                "parameters": [
                    {"name": "booking_id", "in": "path", "required": True, "schema": {"type": "string"}}
                ],
                "responses": {"200": {"description": "Cancelled"}},
            }
        },
    },
}

ALL_EVAL_SPECS = [
    ("Demo Store Inventory API", DEMO_STORE_SPEC),
    ("Billing & Subscriptions API", BILLING_SPEC),
    ("User Identity Service", USER_MGMT_SPEC),
    ("IoT Telemetry Ingestion", IOT_TELEMETRY_SPEC),
    ("Hospitality Booking API", HOSPITALITY_SPEC),
]
