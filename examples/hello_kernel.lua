-- Starter example for PawlObfuscator
local function greet(target, version)
  return string.format("Booted %s (kernel v%s)", target, version)
end

for i = 1, 3 do
  print(i, greet("PawlObfuscator", "0.2.0"))
end
