// =============================================================================
// MongoDB Initialization Script
// =============================================================================

// Switch to the application database
db = db.getSiblingDB('green_power_nosql');

// Create collections with validation schemas
db.createCollection('audit_logs', {
    validator: {
        $jsonSchema: {
            bsonType: 'object',
            required: ['action', 'timestamp', 'user_id'],
            properties: {
                action: {
                    bsonType: 'string',
                    description: 'Action performed'
                },
                timestamp: {
                    bsonType: 'date',
                    description: 'When the action occurred'
                },
                user_id: {
                    bsonType: ['string', 'null'],
                    description: 'User who performed the action'
                },
                ip_address: {
                    bsonType: ['string', 'null'],
                    description: 'IP address of the request'
                },
                resource: {
                    bsonType: ['string', 'null'],
                    description: 'Resource affected'
                },
                details: {
                    bsonType: 'object',
                    description: 'Additional details'
                }
            }
        }
    }
});

// Create indexes for audit_logs
db.audit_logs.createIndex({ 'timestamp': -1 });
db.audit_logs.createIndex({ 'user_id': 1 });
db.audit_logs.createIndex({ 'action': 1 });
db.audit_logs.createIndex({ 'resource': 1 });

// Create analytics collection
db.createCollection('analytics_events', {
    validator: {
        $jsonSchema: {
            bsonType: 'object',
            required: ['event_type', 'timestamp'],
            properties: {
                event_type: {
                    bsonType: 'string',
                    description: 'Type of analytics event'
                },
                timestamp: {
                    bsonType: 'date',
                    description: 'When the event occurred'
                },
                session_id: {
                    bsonType: ['string', 'null'],
                    description: 'Session identifier'
                },
                user_id: {
                    bsonType: ['string', 'null'],
                    description: 'User identifier'
                },
                properties: {
                    bsonType: 'object',
                    description: 'Event properties'
                }
            }
        }
    }
});

// Create indexes for analytics_events
db.analytics_events.createIndex({ 'timestamp': -1 });
db.analytics_events.createIndex({ 'event_type': 1 });
db.analytics_events.createIndex({ 'user_id': 1 });
db.analytics_events.createIndex({ 'session_id': 1 });

// Time-series optimized index for analytics
db.analytics_events.createIndex(
    { 'timestamp': -1, 'event_type': 1 },
    { name: 'ts_event_type_compound' }
);

print('MongoDB initialization complete');
