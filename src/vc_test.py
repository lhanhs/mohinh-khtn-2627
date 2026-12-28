from vc import VC
vc = VC("src/images")
vc.build()
result = vc.recognize("../test_images/anthracnose_countertest.jpg")
print(result)
# EXPECTED: anthracnose
result = vc.recognize("test.jpg")
print(result)
# EXPECTED: healthy
'''
These are still particularly simple tests. Accuracy will lower with more complex images with more details.  
'''