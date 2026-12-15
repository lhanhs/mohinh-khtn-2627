from vc import VC
vc = VC("src/images")
vc.build()
result = vc.recognize("anthracnose_countertest.jpg")
print(result)
# EXPECTED: anthracnose
result = vc.recognize("test.jpg")
print(result)
# EXPECTED: healthy