-- Demonstrates metatables, methods, varargs, and host callbacks
local Entity = {}
Entity.__index = Entity

function Entity.new(name, hp)
  return setmetatable({ name = name, hp = hp, log = {} }, Entity)
end

function Entity:damage(amount, source)
  self.hp = math.max(0, self.hp - amount)
  self.log[#self.log + 1] = string.format("%s took %d from %s", self.name, amount, source)
  return self.hp
end

function Entity:__tostring()
  return string.format("<Entity %s hp=%d>", self.name, self.hp)
end

local hero = Entity.new("Aegis", 100)
hero:damage(25, "Trap")
hero:damage(15, "Sentinel")
print(tostring(hero))
for i, entry in ipairs(hero.log) do
  print(i, entry)
end
