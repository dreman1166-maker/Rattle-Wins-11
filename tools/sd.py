import mirdump as M
header, depth, foreign, crates, pos, n = M.parse_mir('hello.mir')
for i,name,data in crates[0][1]:
    print(name, data.hex())
