local offsets, meta, bucket, alerts = KEYS[1], KEYS[2], KEYS[3], KEYS[4]
local partition, offset, zone = ARGV[1], ARGV[2], ARGV[3]
local previous = redis.call('HGET', offsets, partition)

-- Compare decimal strings so Kafka offsets retain their full integer precision.
if previous and (#previous > #offset or (#previous == #offset and previous >= offset)) then
    return 0
end

if zone == '' then
    redis.call('HINCRBY', meta, 'rejected', 1)
else
    local timestamp, expires = tonumber(ARGV[4]), tonumber(ARGV[5])
    local now = tonumber(redis.call('TIME')[1])
    local last = tonumber(redis.call('HGET', meta, 'last_timestamp') or '0')
    redis.call('HINCRBY', meta, 'processed', 1)
    if timestamp > last then
        redis.call('HSET', meta, 'last_timestamp', timestamp)
    end

    if expires > now then
        redis.call('HINCRBY', bucket, zone .. ':count', 1)
        redis.call('HINCRBY', bucket, zone .. ':temperature', ARGV[6])
        redis.call('HINCRBY', bucket, zone .. ':humidity', ARGV[7])
        redis.call('EXPIREAT', bucket, expires)

        if ARGV[8] ~= '' then
            redis.call('HINCRBY', bucket, zone .. ':alerts', 1)
            redis.call('LPUSH', alerts, ARGV[8])
            redis.call('LTRIM', alerts, 0, 63)
            redis.call('EXPIRE', alerts, tonumber(ARGV[9]))
        end
    end
end

redis.call('HSET', offsets, partition, offset)
return 1
