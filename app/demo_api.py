"""
SpecProbe Vulnerable Demo Target API
Built-in routes simulating realistic backend flaws (unhandled ZeroDivision,
KeyError, and bad type conversions) for 1-click hackathon evaluation.
"""

from typing import Any
from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse

demo_router = APIRouter(prefix="/demo-api", tags=["Demo Target API"])

# In-memory mock store
PRODUCTS_DB = [
    {"id": 1, "name": "Mechanical Keyboard", "price": 129.99, "category": "peripherals", "stock": 42},
    {"id": 2, "name": "Ultra-Wide Monitor", "price": 499.50, "category": "monitors", "stock": 15},
    {"id": 3, "name": "Wireless Gaming Mouse", "price": 79.00, "category": "peripherals", "stock": 58},
]

ORDERS_DB = []


@demo_router.get("/products", summary="List products with pagination")
async def list_products(
    offset: int = Query(default=0, description="Offset for pagination"),
    limit: int = Query(default=10, description="Number of items to return"),
    category: str | None = Query(default=None, description="Optional category filter"),
):
    if offset < 0:
        raise ValueError(f"CRASH: Negative offset {offset} not permitted in memory buffer")

    if limit == 0:
        _ = len(PRODUCTS_DB) // limit

    filtered = PRODUCTS_DB
    if category:
        filtered = [p for p in filtered if p["category"].lower() == category.lower()]

    return {
        "total": len(filtered),
        "offset": offset,
        "limit": limit,
        "items": filtered[offset : offset + limit],
    }


@demo_router.post("/products", summary="Create a new product")
async def create_product(request: Request):
    try:
        body: dict[str, Any] = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    if "name" not in body:
        raise KeyError("name is required in product definition payload")

    price = body.get("price")
    if price is None:
        raise KeyError("price field is required")

    try:
        price_float = float(price)
    except (ValueError, TypeError):
        raise HTTPException(status_code=422, detail="Price must be a valid float")

    if price_float <= 0:
        _ = 100.0 / price_float

    new_prod = {
        "id": len(PRODUCTS_DB) + 1,
        "name": str(body["name"]),
        "price": price_float,
        "category": body.get("category", "general"),
        "stock": int(body.get("stock", 0)),
    }
    PRODUCTS_DB.append(new_prod)
    return JSONResponse(status_code=201, content=new_prod)


@demo_router.post("/orders", summary="Place a new order")
async def place_order(request: Request):
    try:
        data: dict[str, Any] = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Malformed JSON")

    quantity = data.get("quantity")
    if quantity is None:
        raise HTTPException(status_code=400, detail="Missing quantity")

    try:
        qty_int = int(quantity)
    except (ValueError, TypeError):
        raise HTTPException(status_code=422, detail="quantity must be integer")

    if qty_int <= 0:
        _ = 100 // qty_int

    customer = data.get("customer")
    if not isinstance(customer, dict):
        tier = customer["tier"]
    else:
        tier = customer.get("tier", "standard")

    order = {
        "order_id": f"ORD-{len(ORDERS_DB) + 1001}",
        "product_id": data.get("product_id", 1),
        "quantity": qty_int,
        "customer_tier": tier,
        "status": "confirmed",
    }
    ORDERS_DB.append(order)
    return JSONResponse(status_code=201, content=order)


@demo_router.delete("/products/{product_id}", summary="Delete product by ID")
async def delete_product(product_id: int):
    """
    Destructive method for testing safe mode.
    """
    return {"message": f"Product {product_id} deleted successfully."}


@demo_router.get("/openapi.json", include_in_schema=False)
async def get_demo_openapi():
    """Serves the exact OpenAPI 3.0 specification for the demo API."""
    return JSONResponse(content=DEMO_OPENAPI_SPEC)


# Embedded complete OpenAPI 3.0 schema for the demo routes
DEMO_OPENAPI_SPEC: dict[str, Any] = {
    "openapi": "3.0.3",
    "info": {
        "title": "SpecProbe Vulnerable Demo Target API",
        "description": "Realistic microservice endpoints with boundary, type, and null-check vulnerabilities.",
        "version": "1.0.0",
    },
    "servers": [
        {"url": "http://127.0.0.1:8000", "description": "Local SpecProbe Demo Instance"}
    ],
    "paths": {
        "/demo-api/products": {
            "get": {
                "summary": "List products with pagination",
                "description": "Retrieves paginated products. Prone to crashes on negative offset or zero limit.",
                "parameters": [
                    {
                        "name": "offset",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "integer", "default": 0, "minimum": 0},
                        "description": "Index of first item to return",
                    },
                    {
                        "name": "limit",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "integer", "default": 10, "minimum": 1, "maximum": 100},
                        "description": "Max number of items to return",
                    },
                    {
                        "name": "category",
                        "in": "query",
                        "required": False,
                        "schema": {"type": "string"},
                        "description": "Filter by product category",
                    },
                ],
                "responses": {
                    "200": {
                        "description": "Successful product list",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "total": {"type": "integer"},
                                        "offset": {"type": "integer"},
                                        "limit": {"type": "integer"},
                                        "items": {
                                            "type": "array",
                                            "items": {"$ref": "#/components/schemas/Product"},
                                        },
                                    },
                                }
                            }
                        },
                    },
                    "400": {"description": "Invalid query parameters"},
                },
            },
            "post": {
                "summary": "Create a new product",
                "description": "Creates a product. Prone to ZeroDivisionError if price <= 0, and KeyError if name is omitted.",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/CreateProductRequest"}
                        }
                    },
                },
                "responses": {
                    "201": {
                        "description": "Product created",
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/Product"}
                            }
                        },
                    },
                    "400": {"description": "Bad Request or Missing Field"},
                    "422": {"description": "Validation Error"},
                },
            },
        },
        "/demo-api/orders": {
            "post": {
                "summary": "Place a new customer order",
                "description": "Creates an order. Prone to ZeroDivisionError if quantity <= 0 and KeyError on nested customer object.",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/CreateOrderRequest"}
                        }
                    },
                },
                "responses": {
                    "201": {"description": "Order created successfully"},
                    "400": {"description": "Bad Request"},
                    "422": {"description": "Validation Error"},
                },
            }
        },
        "/demo-api/products/{product_id}": {
            "delete": {
                "summary": "Delete product by ID",
                "description": "Destructive endpoint to test safe mode behavior.",
                "parameters": [
                    {
                        "name": "product_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "integer"},
                    }
                ],
                "responses": {
                    "200": {"description": "Product deleted successfully"},
                    "404": {"description": "Product not found"},
                },
            }
        },
    },
    "components": {
        "schemas": {
            "Product": {
                "type": "object",
                "required": ["id", "name", "price"],
                "properties": {
                    "id": {"type": "integer"},
                    "name": {"type": "string"},
                    "price": {"type": "number"},
                    "category": {"type": "string"},
                    "stock": {"type": "integer"},
                },
            },
            "CreateProductRequest": {
                "type": "object",
                "required": ["name", "price"],
                "properties": {
                    "name": {"type": "string", "minLength": 1, "maxLength": 100},
                    "price": {"type": "number", "minimum": 0.01},
                    "category": {"type": "string"},
                    "stock": {"type": "integer", "minimum": 0},
                },
            },
            "CustomerInfo": {
                "type": "object",
                "required": ["email"],
                "properties": {
                    "email": {"type": "string", "format": "email"},
                    "tier": {"type": "string", "enum": ["standard", "gold", "vip"]},
                },
            },
            "CreateOrderRequest": {
                "type": "object",
                "required": ["product_id", "quantity", "customer"],
                "properties": {
                    "product_id": {"type": "integer"},
                    "quantity": {"type": "integer", "minimum": 1},
                    "customer": {"$ref": "#/components/schemas/CustomerInfo"},
                },
            },
        }
    },
}
