-- Demonstrates closures, shared upvalues, and O(1)-stack tail recursion
local function make_memo_fib()
  local cache = { [0] = 0, [1] = 1 }
  local hits = 0

  local function fib(n)
    if cache[n] ~= nil then
      hits = hits + 1
      return cache[n]
    end
    local val = fib(n - 1) + fib(n - 2)
    cache[n] = val
    return val
  end

  local function stats()
    return hits
  end

  return fib, stats
end

local function tail_sum(n, acc)
  if n <= 0 then return acc end
  return tail_sum(n - 1, acc + n)
end

local fib, stats = make_memo_fib()
print("fib(20) =", fib(20), "cache_hits =", stats())
print("tail_sum(2000) =", tail_sum(2000, 0))
