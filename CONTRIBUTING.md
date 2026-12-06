# Contributing to PawlObfuscator

Thank you for helping make **PawlObfuscator** simpler, stronger, and cleaner!

## Design Rules

1. **Zero External Dependencies:** Keep the compiler (`pawlobfuscator/`) strictly Python 3.10+ standard library only.
2. **Universal Lua Portability:** Never emit Lua 5.3+ bitwise operator syntax (`&`, `|`, `~`, `<<`, `>>`, `//`) or `string.unpack` inside `pawlobfuscator/runtime/emitter.py`. Every generated output must remain compatible across Lua 5.1, LuaJIT, Luau, Lua 5.3, and Lua 5.4.
3. **Exact 31-bit / 52-bit Arithmetic Bounds:** Any arithmetic shared between Python passes and the emitted Lua runtime must keep intermediates strictly below $2^{53}$ so IEEE-754 `double` runtimes match 64-bit integer runtimes bit-for-bit.

## Development Workflow

```bash
# Install in editable mode
pip install -e .

# Run the full test suite (lexer, parser, compiler, passes, and Lua execution)
python -m unittest discover -s tests -v
```
