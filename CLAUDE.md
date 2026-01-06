# Green Power Backend

Enterprise-grade Django backend for IoT power monitoring system. Receives real-time data from power meters, solar inverters, and environmental sensors via MQTT and TCP protocols, stores in MongoDB, and broadcasts to frontend via WebSocket.

## Tech Stack

- **Framework**: Django 5.x with Django REST Framework
- **Databases**: PostgreSQL (users/auth), MongoDB (time-series IoT data)
- **Cache/Broker**: Redis (caching, Celery broker, WebSocket channel layer)
- **Async**: Django Channels (WebSocket), Celery (background tasks)
- **Auth**: JWT (djangorestframework-simplejwt)
- **Protocols**: MQTT (paho-mqtt), TCP socket server
- **Validation**: Pydantic v2
- **Docs**: drf-spectacular (OpenAPI/Swagger)
- **Deployment**: Docker, Daphne (ASGI)

## Project Structure

```
green_power_backend/
├── apps/
│   ├── core/                    # Main application
│   │   ├── consumers.py         # WebSocket consumers (Grid, Solar, etc.)
│   │   ├── mongodb.py           # MongoDB connection manager
│   │   ├── mqtt.py              # MQTT subscriber service
│   │   ├── tcp_server.py        # TCP socket server for solar data
│   │   ├── schemas.py           # Pydantic validation models
│   │   ├── routing.py           # WebSocket URL routing
│   │   ├── views.py             # REST API views
│   │   ├── urls.py              # REST API URLs
│   │   ├── throttling.py        # Rate limiting
│   │   ├── services/            # MongoDB data services
│   │   │   ├── grid_data.py
│   │   │   ├── environment_data.py
│   │   │   ├── generator_data.py
│   │   │   └── solar_data.py
│   │   └── management/commands/
│   │       ├── mqtt_subscriber.py
│   │       └── tcp_server.py
│   └── users/                   # User authentication app
│       ├── models.py            # Custom User model
│       ├── serializers.py       # DRF serializers
│       └── views.py             # Auth endpoints
├── config/
│   ├── settings/
│   │   ├── base.py              # Base settings
│   │   ├── development.py
│   │   ├── staging.py
│   │   └── production.py
│   ├── urls.py                  # Root URL config
│   ├── asgi.py                  # ASGI config (Daphne)
│   └── celery.py                # Celery config
├── requirements/
│   ├── base.txt
│   ├── development.txt
│   └── production.txt
└── docker-compose.yml
```

## Data Flow Architecture

### 1. MQTT Data Flow (Grid, Environment, Generator)
```
MQTT Broker → mqtt.py (subscriber) → Pydantic validation → MongoDB → WebSocket broadcast
```

**Topic Routing:**
| Topic | Collection | Data Type |
|-------|------------|-----------|
| `MQTT_RT_DATA` | `grid_data` | Real-time power data |
| `MQTT_DAY_DATA` | `grid_data` | Daily energy data |
| `MQTT_ENY_FRZ` | `grid_data` | Frozen energy data |
| `MQTT_ENY_NOW` | `grid_data` | Current energy data |
| `CCCL/PURBACHAL/ENV_01` | `environment_data` | Environmental sensors |
| `CCCL/PURBACHAL/ENM_01` | `generator_data` | Generator/energy meter |

### 2. TCP Data Flow (Solar/Inverter)
```
Device → tcp_server.py (port 6000) → Binary parsing → Pydantic validation → MongoDB → WebSocket broadcast
```

**Solar Collections (with TTL):**
| Collection | Retention | Description |
|------------|-----------|-------------|
| `solar_data` | Permanent | All historical data |
| `today_solar_data` | 24 hours | TTL index auto-deletes |
| `current_month_solar_data` | 30 days | TTL index auto-deletes |

### 3. WebSocket Endpoints
| Endpoint | Consumer | Data Type |
|----------|----------|-----------|
| `ws/grid-data/` | `GridDataConsumer` | Grid power data |
| `ws/solar-data/` | `SolarDataConsumer` | Solar inverter data |

## MongoDB Collections

All time-series IoT data is stored in MongoDB:

```python
# grid_data document
{
    "topic": str,           # MQTT topic
    "time_value": str,      # Timestamp from device (YYYYMMDDHHMMSS)
    "parsed_time": datetime,
    "data": dict,           # Combined message data
    "message_count": int,   # Messages combined
    "received_at": datetime,
    "metadata": dict
}

# environment_data document
{
    "topic": str,
    "pm1_0": int,           # PM1.0 (ug/m3)
    "pm2_5": int,           # PM2.5 (ug/m3)
    "pm10_0": int,          # PM10.0 (ug/m3)
    "humidity": float,      # Percentage
    "temp_1": float,        # Celsius
    "dew_point": float,     # Celsius
    "timestamp": datetime,
    "received_at": datetime
}

# generator_data document
{
    "topic": str,
    "timestamp_ms": int,    # Unix timestamp (ms)
    "timestamp": datetime,
    "data": dict,           # Flexible payload
    "received_at": datetime
}

# solar_data document
{
    "client_id": str,              # "IP:port"
    "current": [float, ...],       # Current readings
    "power": [float, ...],         # Power readings
    "energy_consumption": [float, ...],  # Energy readings
    "timestamp": datetime
}
```

## REST API Endpoints

Base URL: `/api/v1/`

### Health & System
- `GET /health/` - Basic health check
- `GET /health/ready/` - Readiness (all deps)
- `GET /health/live/` - Liveness probe
- `GET /system/info/` - System information

### Grid Data
- `GET /grid-data/` - List with pagination
- `GET /grid-data/latest/` - Latest entries
- `GET /grid-data/topics/` - Available topics
- `GET /grid-data/stats/` - Collection stats
- `GET /grid-data/topic/<topic>/` - Filter by topic
- `GET /grid-data/<id>/` - Single document

### Environment Data
- `GET /environment-data/` - List
- `GET /environment-data/latest/` - Latest entries
- `GET /environment-data/stats/` - Stats

### Generator Data
- `GET /generator-data/` - List
- `GET /generator-data/latest/` - Latest entries
- `GET /generator-data/stats/` - Stats

### Solar Data
- `GET /solar-data/` - List (supports `collection` param)
- `GET /solar-data/latest/` - Latest entries
- `GET /solar-data/today/` - Today's data (TTL collection)
- `GET /solar-data/month/` - Month's data (TTL collection)
- `GET /solar-data/stats/` - All collection stats

### Authentication (`/api/v1/auth/`)
- `POST /register/` - User registration
- `POST /login/` - JWT token pair
- `POST /token/refresh/` - Refresh access token
- `POST /logout/` - Blacklist refresh token
- `GET /me/` - Current user profile
- `PUT /me/` - Update profile
- `POST /change-password/` - Change password
- `POST /password-reset/` - Request reset
- `POST /password-reset/confirm/` - Confirm reset

## Management Commands

```bash
# Run MQTT subscriber (connects to broker, receives messages)
python manage.py mqtt_subscriber
python manage.py mqtt_subscriber --broker localhost --port 1883

# Run TCP server (listens for solar/inverter devices)
python manage.py tcp_server
python manage.py tcp_server --host 0.0.0.0 --port 6000
```

## Key Configuration (Django Settings)

```python
# MQTT Configuration
MQTT_BROKER = env('MQTT_BROKER', default='localhost')
MQTT_PORT = env.int('MQTT_PORT', default=1883)
MQTT_USERNAME = env('MQTT_USERNAME', default=None)
MQTT_PASSWORD = env('MQTT_PASSWORD', default=None)
MQTT_TOPICS = ['MQTT_RT_DATA', 'MQTT_DAY_DATA', 'MQTT_ENY_FRZ', 'MQTT_ENY_NOW',
               'CCCL/PURBACHAL/ENV_01', 'CCCL/PURBACHAL/ENM_01']

# TCP Server Configuration
TCP_SERVER_HOST = env('TCP_SERVER_HOST', default='0.0.0.0')
TCP_SERVER_PORT = env.int('TCP_SERVER_PORT', default=6000)

# MongoDB Configuration
MONGODB_URI = env('MONGODB_URI', default='mongodb://localhost:27017')
MONGODB_DATABASE = env('MONGODB_DATABASE', default='green_power')

# WebSocket Groups
WEBSOCKET_GRID_DATA_GROUP = 'grid_data_updates'
WEBSOCKET_SOLAR_DATA_GROUP = 'solar_data_updates'
WEBSOCKET_ENVIRONMENT_DATA_GROUP = 'environment_data_updates'
WEBSOCKET_GENERATOR_DATA_GROUP = 'generator_data_updates'
```

## Docker Services

```bash
# Start all services
docker-compose up -d

# Services:
# - web: Django/Daphne (port 8000)
# - postgres: PostgreSQL (port 5432)
# - mongodb: MongoDB (port 27017)
# - redis: Redis (port 6379)
# - celery: Celery worker
# - celerybeat: Celery beat scheduler
# - mqtt_subscriber: MQTT service
# - tcp_server: TCP socket server (port 6000)
```

## Development Notes

### Adding New MQTT Topics
1. Add topic to `TOPIC_DATA_TYPE_MAP` in `apps/core/schemas.py`
2. Create Pydantic model if needed
3. Add handler in `apps/core/mqtt.py` `_on_message()`
4. Create service in `apps/core/services/`
5. Add API endpoints in `apps/core/views.py`
6. Update URLs in `apps/core/urls.py`

### Message Combining (Grid Data)
Grid data uses message combining based on `isend` flag:
- Messages with same `topic` and `time` are combined
- When `isend='1'`, combined packet is stored and broadcast
- Other data types (environment, generator, solar) process immediately

### Pydantic Validation
All data is validated before storage and broadcast:
- `apps/core/schemas.py` contains all models
- `validate_*_input()` functions for storage
- `validate_*_broadcast_data()` for WebSocket

### Rate Limiting
Auth endpoints have rate limiting via `apps/core/throttling.py`:
- Login: 5 requests/minute
- Register: 3 requests/minute
- Password reset: 3 requests/minute
