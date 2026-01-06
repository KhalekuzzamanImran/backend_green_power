"""
Pydantic schemas for data validation in Green Power Backend.

Provides validation for MQTT messages and data before storage and broadcast.
Supports multiple data types: Grid Data, Environment Data, and Generator Data.
"""

from datetime import datetime
from enum import Enum
from typing import Any, Union

from pydantic import BaseModel, ConfigDict, Field, RootModel, field_validator


class MQTTMessageBase(BaseModel):
    """Base schema for MQTT message validation."""

    model_config = ConfigDict(extra='allow')

    id: str = Field(..., description="Device/meter ID")
    time: str = Field(..., description="Timestamp in format YYYYMMDDHHMMSS")
    isend: str = Field(..., description="End of packet indicator (0 or 1)")

    @field_validator('time')
    @classmethod
    def validate_time_format(cls, v: str) -> str:
        """Validate time is in correct format."""
        if not v:
            raise ValueError('Time cannot be empty')
        if len(v) != 14:
            raise ValueError(f'Time must be 14 characters (YYYYMMDDHHMMSS), got {len(v)}')
        try:
            datetime.strptime(v, '%Y%m%d%H%M%S')
        except ValueError:
            raise ValueError(f'Invalid time format: {v}. Expected YYYYMMDDHHMMSS')
        return v

    @field_validator('isend')
    @classmethod
    def validate_isend(cls, v: str) -> str:
        """Validate isend is 0 or 1."""
        if v not in ('0', '1'):
            raise ValueError(f'isend must be "0" or "1", got "{v}"')
        return v


class MQTTRealTimeData(MQTTMessageBase):
    """Schema for real-time power data (MQTT_RT_DATA topic)."""

    # Voltage measurements
    ua: float | None = Field(None, ge=0, description="Phase A voltage")
    ub: float | None = Field(None, ge=0, description="Phase B voltage")
    uc: float | None = Field(None, ge=0, description="Phase C voltage")
    uab: float | None = Field(None, ge=0, description="Line voltage AB")
    ubc: float | None = Field(None, ge=0, description="Line voltage BC")
    uca: float | None = Field(None, ge=0, description="Line voltage CA")

    # Current measurements
    ia: float | None = Field(None, ge=0, description="Phase A current")
    ib: float | None = Field(None, ge=0, description="Phase B current")
    ic: float | None = Field(None, ge=0, description="Phase C current")

    # Power measurements
    pa: float | None = Field(None, description="Phase A active power")
    pb: float | None = Field(None, description="Phase B active power")
    pc: float | None = Field(None, description="Phase C active power")
    zyggl: float | None = Field(None, description="Total active power")

    qa: float | None = Field(None, description="Phase A reactive power")
    qb: float | None = Field(None, description="Phase B reactive power")
    qc: float | None = Field(None, description="Phase C reactive power")
    zwggl: float | None = Field(None, description="Total reactive power")

    sa: float | None = Field(None, description="Phase A apparent power")
    sb: float | None = Field(None, description="Phase B apparent power")
    sc: float | None = Field(None, description="Phase C apparent power")
    zszgl: float | None = Field(None, description="Total apparent power")

    # Power factor
    pfa: float | None = Field(None, ge=-1, le=1, description="Phase A power factor")
    pfb: float | None = Field(None, ge=-1, le=1, description="Phase B power factor")
    pfc: float | None = Field(None, ge=-1, le=1, description="Phase C power factor")
    zglys: float | None = Field(None, ge=-1, le=1, description="Total power factor")

    # Frequency
    f: float | None = Field(None, ge=45, le=65, description="Frequency in Hz")


class MQTTDayData(MQTTMessageBase):
    """Schema for daily energy data (MQTT_DAY_DATA topic)."""

    zydvsz: float | None = Field(None, ge=0, description="Forward active energy")
    fydvsz: float | None = Field(None, ge=0, description="Reverse active energy")
    zy6sz: float | None = Field(None, ge=0, description="Forward reactive energy")
    fy6sz: float | None = Field(None, ge=0, description="Reverse reactive energy")


class MQTTEnergyFreeze(MQTTMessageBase):
    """Schema for frozen energy data (MQTT_ENY_FRZ topic)."""

    zydvdd: float | None = Field(None, ge=0, description="Forward active energy freeze")
    fydvdd: float | None = Field(None, ge=0, description="Reverse active energy freeze")
    zy6dd: float | None = Field(None, ge=0, description="Forward reactive energy freeze")
    fy6dd: float | None = Field(None, ge=0, description="Reverse reactive energy freeze")
    mfhl: float | None = Field(None, ge=0, description="Demand")


class MQTTEnergyNow(MQTTMessageBase):
    """Schema for current energy data (MQTT_ENY_NOW topic)."""

    zyggl: float | None = Field(None, description="Total active power")
    zwggl: float | None = Field(None, description="Total reactive power")
    zszgl: float | None = Field(None, description="Total apparent power")


class GridDataInput(BaseModel):
    """Schema for validating grid data before storage."""

    model_config = ConfigDict(extra='forbid')

    topic: str = Field(..., min_length=1, max_length=100, description="MQTT topic name")
    time_value: str = Field(..., description="Time value from MQTT message")
    data: dict[str, Any] = Field(..., description="Combined message data")
    message_count: int = Field(default=1, ge=1, description="Number of combined messages")
    metadata: dict[str, Any] | None = Field(default=None, description="Additional metadata")

    @field_validator('topic')
    @classmethod
    def validate_topic(cls, v: str) -> str:
        """Validate topic name."""
        if not v or not v.strip():
            raise ValueError('Topic cannot be empty')
        return v.strip()

    @field_validator('data')
    @classmethod
    def validate_data_not_empty(cls, v: dict) -> dict:
        """Ensure data is not empty."""
        if not v:
            raise ValueError('Data cannot be empty')
        return v


class GridDataOutput(BaseModel):
    """Schema for grid data output (API responses)."""

    model_config = ConfigDict(from_attributes=True)

    id: str = Field(..., alias='_id', description="MongoDB document ID")
    topic: str = Field(..., description="MQTT topic name")
    time_value: str = Field(..., description="Time value from MQTT message")
    parsed_time: datetime | None = Field(None, description="Parsed timestamp")
    data: dict[str, Any] = Field(..., description="Combined message data")
    message_count: int = Field(..., description="Number of combined messages")
    received_at: datetime = Field(..., description="When data was received")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Additional metadata")


class GridDataBroadcast(BaseModel):
    """Schema for WebSocket broadcast data."""

    model_config = ConfigDict(extra='forbid')

    type: str = Field(default='grid_data', description="Message type")
    topic: str = Field(..., description="MQTT topic name")
    time_value: str = Field(..., description="Time value from MQTT message")
    data: dict[str, Any] = Field(..., description="Validated message data")
    message_count: int = Field(default=1, ge=1, description="Number of combined messages")
    timestamp: str = Field(..., description="Broadcast timestamp (ISO format)")
    document_id: str | None = Field(None, description="MongoDB document ID if stored")


# =============================================================================
# ENVIRONMENT DATA MODELS (CCCL/PURBACHAL/ENV_01 topic)
# =============================================================================


class EnvironmentDataModel(BaseModel):
    """Schema for environment sensor data."""

    model_config = ConfigDict(populate_by_name=True)

    pm1_0: int = Field(..., alias='pm1_0(ug/m3)', ge=0, description="PM1.0 concentration (ug/m3)")
    pm2_5: int = Field(..., alias='pm2_5(ug/m3)', ge=0, description="PM2.5 concentration (ug/m3)")
    pm10_0: int = Field(..., alias='pm10_0(ug/m3)', ge=0, description="PM10.0 concentration (ug/m3)")
    humidity: float = Field(..., alias='hum(%)', ge=0, le=100, description="Humidity percentage")
    temp_1: float = Field(..., alias='temp_1(*C)', description="Temperature in Celsius")
    dew_point: float = Field(..., alias='dp(*C)', description="Dew point in Celsius")
    timestamp: datetime = Field(..., description="Timestamp of the reading")


class EnvironmentDataInput(BaseModel):
    """Schema for validating environment data before storage."""

    model_config = ConfigDict(extra='forbid')

    topic: str = Field(..., min_length=1, max_length=100, description="MQTT topic name")
    data: EnvironmentDataModel = Field(..., description="Validated environment data")
    metadata: dict[str, Any] | None = Field(default=None, description="Additional metadata")

    @field_validator('topic')
    @classmethod
    def validate_topic(cls, v: str) -> str:
        """Validate topic name."""
        if not v or not v.strip():
            raise ValueError('Topic cannot be empty')
        return v.strip()


class EnvironmentDataBroadcast(BaseModel):
    """Schema for environment data WebSocket broadcast."""

    model_config = ConfigDict(extra='forbid')

    type: str = Field(default='environment_data', description="Message type")
    topic: str = Field(..., description="MQTT topic name")
    data: dict[str, Any] = Field(..., description="Validated environment data")
    timestamp: str = Field(..., description="Broadcast timestamp (ISO format)")
    document_id: str | None = Field(None, description="MongoDB document ID if stored")


# =============================================================================
# GENERATOR DATA MODELS (CCCL/PURBACHAL/ENM_01 topic)
# =============================================================================


class GeneratorPayload(RootModel[dict[str, Union[int, float, str]]]):
    """Flexible payload for generator data."""
    pass


class GeneratorDataModel(BaseModel):
    """Schema for generator/energy meter data."""

    timestamp: int = Field(..., ge=0, description="Unix timestamp in milliseconds")
    payload: GeneratorPayload = Field(..., description="Generator data payload")

    def model_dump(self, *args, **kwargs) -> dict[str, Any]:
        """Flatten the payload into the output."""
        base = super().model_dump(*args, **kwargs)
        return {
            "timestamp": base["timestamp"],
            **base["payload"]
        }

    @classmethod
    def from_flat_dict(cls, data: dict[str, Any]) -> "GeneratorDataModel":
        """Create a GeneratorDataModel from a flat dictionary."""
        data_copy = data.copy()
        ts = data_copy.pop("timestamp", None)
        if ts is None:
            raise ValueError("timestamp is required")
        return cls(timestamp=ts, payload=GeneratorPayload(data_copy))


class GeneratorDataInput(BaseModel):
    """Schema for validating generator data before storage."""

    model_config = ConfigDict(extra='forbid')

    topic: str = Field(..., min_length=1, max_length=100, description="MQTT topic name")
    data: dict[str, Any] = Field(..., description="Generator data (flattened)")
    timestamp_ms: int = Field(..., ge=0, description="Unix timestamp in milliseconds")
    metadata: dict[str, Any] | None = Field(default=None, description="Additional metadata")

    @field_validator('topic')
    @classmethod
    def validate_topic(cls, v: str) -> str:
        """Validate topic name."""
        if not v or not v.strip():
            raise ValueError('Topic cannot be empty')
        return v.strip()

    @field_validator('data')
    @classmethod
    def validate_data_not_empty(cls, v: dict) -> dict:
        """Ensure data is not empty."""
        if not v:
            raise ValueError('Data cannot be empty')
        return v


class GeneratorDataBroadcast(BaseModel):
    """Schema for generator data WebSocket broadcast."""

    model_config = ConfigDict(extra='forbid')

    type: str = Field(default='generator_data', description="Message type")
    topic: str = Field(..., description="MQTT topic name")
    data: dict[str, Any] = Field(..., description="Validated generator data")
    timestamp: str = Field(..., description="Broadcast timestamp (ISO format)")
    document_id: str | None = Field(None, description="MongoDB document ID if stored")


# =============================================================================
# DATA TYPE ENUMERATION AND ROUTING
# =============================================================================


class DataType(str, Enum):
    """Enumeration of data types for routing."""
    GRID_DATA = "grid_data"
    ENVIRONMENT_DATA = "environment_data"
    GENERATOR_DATA = "generator_data"
    UNKNOWN = "unknown"


# Topic to data type mapping
TOPIC_DATA_TYPE_MAP: dict[str, DataType] = {
    # Grid data topics
    'MQTT_RT_DATA': DataType.GRID_DATA,
    'MQTT_DAY_DATA': DataType.GRID_DATA,
    'MQTT_ENY_FRZ': DataType.GRID_DATA,
    'MQTT_ENY_NOW': DataType.GRID_DATA,
    # Environment data topics
    'CCCL/PURBACHAL/ENV_01': DataType.ENVIRONMENT_DATA,
    # Generator data topics
    'CCCL/PURBACHAL/ENM_01': DataType.GENERATOR_DATA,
}

# Topic to schema mapping for grid data
TOPIC_SCHEMAS: dict[str, type[MQTTMessageBase]] = {
    'MQTT_RT_DATA': MQTTRealTimeData,
    'MQTT_DAY_DATA': MQTTDayData,
    'MQTT_ENY_FRZ': MQTTEnergyFreeze,
    'MQTT_ENY_NOW': MQTTEnergyNow,
}


def get_schema_for_topic(topic: str) -> type[MQTTMessageBase]:
    """Get the appropriate schema for a given topic."""
    return TOPIC_SCHEMAS.get(topic, MQTTMessageBase)


def validate_mqtt_message(topic: str, data: dict[str, Any]) -> tuple[bool, dict[str, Any] | str]:
    """
    Validate an MQTT message against the appropriate schema.

    Args:
        topic: The MQTT topic name.
        data: The message data to validate.

    Returns:
        Tuple of (is_valid, validated_data or error_message)
    """
    schema_class = get_schema_for_topic(topic)

    try:
        validated = schema_class.model_validate(data)
        # Return as dict, including extra fields
        return True, validated.model_dump(mode='python')
    except Exception as e:
        return False, str(e)


def validate_grid_data_input(
    topic: str,
    time_value: str,
    data: dict[str, Any],
    message_count: int = 1,
    metadata: dict[str, Any] | None = None,
) -> tuple[bool, GridDataInput | str]:
    """
    Validate grid data input before storage.

    Args:
        topic: The MQTT topic name.
        time_value: The time value from the message.
        data: The combined message data.
        message_count: Number of messages combined.
        metadata: Additional metadata.

    Returns:
        Tuple of (is_valid, validated_input or error_message)
    """
    try:
        validated = GridDataInput(
            topic=topic,
            time_value=time_value,
            data=data,
            message_count=message_count,
            metadata=metadata,
        )
        return True, validated
    except Exception as e:
        return False, str(e)


def validate_broadcast_data(
    topic: str,
    time_value: str,
    data: dict[str, Any],
    message_count: int = 1,
    timestamp: str | None = None,
    document_id: str | None = None,
) -> tuple[bool, GridDataBroadcast | str]:
    """
    Validate data before WebSocket broadcast.

    Args:
        topic: The MQTT topic name.
        time_value: The time value from the message.
        data: The validated message data.
        message_count: Number of messages combined.
        timestamp: Broadcast timestamp.
        document_id: MongoDB document ID.

    Returns:
        Tuple of (is_valid, validated_broadcast or error_message)
    """
    from datetime import datetime, timezone

    if timestamp is None:
        timestamp = datetime.now(timezone.utc).isoformat()

    try:
        validated = GridDataBroadcast(
            topic=topic,
            time_value=time_value,
            data=data,
            message_count=message_count,
            timestamp=timestamp,
            document_id=document_id,
        )
        return True, validated
    except Exception as e:
        return False, str(e)


# =============================================================================
# TOPIC ROUTING AND DATA TYPE DETECTION
# =============================================================================


def get_data_type_for_topic(topic: str) -> DataType:
    """
    Determine the data type based on the topic.

    Args:
        topic: The MQTT topic name.

    Returns:
        DataType enum value.
    """
    return TOPIC_DATA_TYPE_MAP.get(topic, DataType.UNKNOWN)


def get_collection_name_for_topic(topic: str) -> str:
    """
    Get the MongoDB collection name for a given topic.

    Args:
        topic: The MQTT topic name.

    Returns:
        Collection name string.
    """
    data_type = get_data_type_for_topic(topic)
    return data_type.value


# =============================================================================
# ENVIRONMENT DATA VALIDATION
# =============================================================================


def validate_environment_message(data: dict[str, Any]) -> tuple[bool, EnvironmentDataModel | str]:
    """
    Validate an environment data message.

    Args:
        data: The raw message data from MQTT.

    Returns:
        Tuple of (is_valid, validated_model or error_message)
    """
    try:
        validated = EnvironmentDataModel.model_validate(data)
        return True, validated
    except Exception as e:
        return False, str(e)


def validate_environment_data_input(
    topic: str,
    data: dict[str, Any],
    metadata: dict[str, Any] | None = None,
) -> tuple[bool, dict[str, Any] | str]:
    """
    Validate environment data before storage.

    Args:
        topic: The MQTT topic name.
        data: The raw environment data.
        metadata: Additional metadata.

    Returns:
        Tuple of (is_valid, validated_dict or error_message)
    """
    try:
        # First validate the environment data model
        env_model = EnvironmentDataModel.model_validate(data)

        # Create storage document
        validated_doc = {
            'topic': topic.strip(),
            'pm1_0': env_model.pm1_0,
            'pm2_5': env_model.pm2_5,
            'pm10_0': env_model.pm10_0,
            'humidity': env_model.humidity,
            'temp_1': env_model.temp_1,
            'dew_point': env_model.dew_point,
            'timestamp': env_model.timestamp,
            'metadata': metadata or {},
        }
        return True, validated_doc
    except Exception as e:
        return False, str(e)


def validate_environment_broadcast_data(
    topic: str,
    data: dict[str, Any],
    timestamp: str | None = None,
    document_id: str | None = None,
) -> tuple[bool, EnvironmentDataBroadcast | str]:
    """
    Validate environment data before WebSocket broadcast.

    Args:
        topic: The MQTT topic name.
        data: The validated environment data.
        timestamp: Broadcast timestamp.
        document_id: MongoDB document ID.

    Returns:
        Tuple of (is_valid, validated_broadcast or error_message)
    """
    from datetime import datetime, timezone

    if timestamp is None:
        timestamp = datetime.now(timezone.utc).isoformat()

    try:
        validated = EnvironmentDataBroadcast(
            topic=topic,
            data=data,
            timestamp=timestamp,
            document_id=document_id,
        )
        return True, validated
    except Exception as e:
        return False, str(e)


# =============================================================================
# GENERATOR DATA VALIDATION
# =============================================================================


def validate_generator_message(data: dict[str, Any]) -> tuple[bool, GeneratorDataModel | str]:
    """
    Validate a generator data message.

    Args:
        data: The raw message data from MQTT (flat dict with timestamp).

    Returns:
        Tuple of (is_valid, validated_model or error_message)
    """
    try:
        validated = GeneratorDataModel.from_flat_dict(data)
        return True, validated
    except Exception as e:
        return False, str(e)


def validate_generator_data_input(
    topic: str,
    data: dict[str, Any],
    metadata: dict[str, Any] | None = None,
) -> tuple[bool, dict[str, Any] | str]:
    """
    Validate generator data before storage.

    Args:
        topic: The MQTT topic name.
        data: The raw generator data (flat dict with timestamp).
        metadata: Additional metadata.

    Returns:
        Tuple of (is_valid, validated_dict or error_message)
    """
    try:
        # Validate using the generator model
        gen_model = GeneratorDataModel.from_flat_dict(data)

        # Create storage document with flattened data
        validated_doc = {
            'topic': topic.strip(),
            'timestamp_ms': gen_model.timestamp,
            'timestamp': datetime.fromtimestamp(gen_model.timestamp / 1000),
            'data': gen_model.model_dump(),  # Flattened payload
            'metadata': metadata or {},
        }
        return True, validated_doc
    except Exception as e:
        return False, str(e)


def validate_generator_broadcast_data(
    topic: str,
    data: dict[str, Any],
    timestamp: str | None = None,
    document_id: str | None = None,
) -> tuple[bool, GeneratorDataBroadcast | str]:
    """
    Validate generator data before WebSocket broadcast.

    Args:
        topic: The MQTT topic name.
        data: The validated generator data.
        timestamp: Broadcast timestamp.
        document_id: MongoDB document ID.

    Returns:
        Tuple of (is_valid, validated_broadcast or error_message)
    """
    from datetime import datetime, timezone

    if timestamp is None:
        timestamp = datetime.now(timezone.utc).isoformat()

    try:
        validated = GeneratorDataBroadcast(
            topic=topic,
            data=data,
            timestamp=timestamp,
            document_id=document_id,
        )
        return True, validated
    except Exception as e:
        return False, str(e)


# =============================================================================
# SOLAR DATA MODELS (TCP Server Data)
# =============================================================================


class SolarDataModel(BaseModel):
    """Schema for solar/inverter data from TCP server."""

    model_config = ConfigDict(extra='forbid')

    client_id: str = Field(..., min_length=1, description="Client identifier (IP:port)")
    current: list[float] = Field(..., description="Current readings from inverter")
    power: list[float] = Field(..., description="Power readings from inverter")
    energy_consumption: list[float] = Field(..., description="Energy consumption readings")

    @field_validator('current', 'power', 'energy_consumption')
    @classmethod
    def validate_readings_not_empty(cls, v: list[float]) -> list[float]:
        """Ensure readings list is not empty."""
        if not v:
            raise ValueError('Readings list cannot be empty')
        return v


class SolarDataInput(BaseModel):
    """Schema for validating solar data before storage."""

    model_config = ConfigDict(extra='forbid')

    client_id: str = Field(..., min_length=1, description="Client identifier (IP:port)")
    current: list[float] = Field(..., description="Current readings from inverter")
    power: list[float] = Field(..., description="Power readings from inverter")
    energy_consumption: list[float] = Field(..., description="Energy consumption readings")
    metadata: dict[str, Any] | None = Field(default=None, description="Additional metadata")

    @field_validator('client_id')
    @classmethod
    def validate_client_id(cls, v: str) -> str:
        """Validate client ID format."""
        if not v or not v.strip():
            raise ValueError('Client ID cannot be empty')
        return v.strip()

    @field_validator('current', 'power', 'energy_consumption')
    @classmethod
    def validate_readings(cls, v: list[float]) -> list[float]:
        """Ensure readings list is not empty."""
        if not v:
            raise ValueError('Readings list cannot be empty')
        return v


class SolarDataBroadcast(BaseModel):
    """Schema for solar data WebSocket broadcast."""

    model_config = ConfigDict(extra='forbid')

    type: str = Field(default='solar_data', description="Message type")
    client_id: str = Field(..., description="Client identifier")
    current: list[float] = Field(..., description="Current readings")
    power: list[float] = Field(..., description="Power readings")
    energy_consumption: list[float] = Field(..., description="Energy consumption readings")
    timestamp: str = Field(..., description="Broadcast timestamp (ISO format)")
    document_id: str | None = Field(None, description="MongoDB document ID if stored")


# =============================================================================
# SOLAR DATA VALIDATION FUNCTIONS
# =============================================================================


def validate_solar_data_input(
    client_id: str,
    current: list[float],
    power: list[float],
    energy_consumption: list[float],
    metadata: dict[str, Any] | None = None,
) -> tuple[bool, dict[str, Any] | str]:
    """
    Validate solar data before storage.

    Args:
        client_id: The client identifier (IP:port).
        current: Current readings list.
        power: Power readings list.
        energy_consumption: Energy consumption readings list.
        metadata: Additional metadata.

    Returns:
        Tuple of (is_valid, validated_dict or error_message)
    """
    try:
        validated = SolarDataInput(
            client_id=client_id,
            current=current,
            power=power,
            energy_consumption=energy_consumption,
            metadata=metadata,
        )

        validated_doc = {
            'client_id': validated.client_id,
            'current': validated.current,
            'power': validated.power,
            'energy_consumption': validated.energy_consumption,
            'metadata': validated.metadata or {},
        }
        return True, validated_doc
    except Exception as e:
        return False, str(e)


def validate_solar_broadcast_data(
    client_id: str,
    current: list[float],
    power: list[float],
    energy_consumption: list[float],
    timestamp: str | None = None,
    document_id: str | None = None,
) -> tuple[bool, SolarDataBroadcast | str]:
    """
    Validate solar data before WebSocket broadcast.

    Args:
        client_id: The client identifier.
        current: Current readings list.
        power: Power readings list.
        energy_consumption: Energy consumption readings list.
        timestamp: Broadcast timestamp.
        document_id: MongoDB document ID.

    Returns:
        Tuple of (is_valid, validated_broadcast or error_message)
    """
    from datetime import datetime, timezone

    if timestamp is None:
        timestamp = datetime.now(timezone.utc).isoformat()

    try:
        validated = SolarDataBroadcast(
            client_id=client_id,
            current=current,
            power=power,
            energy_consumption=energy_consumption,
            timestamp=timestamp,
            document_id=document_id,
        )
        return True, validated
    except Exception as e:
        return False, str(e)
