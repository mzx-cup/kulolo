
import sys
from androguard.misc import AnalyzeAPK
a, d, dx = AnalyzeAPK(r"D:\\代码\\.dsh-tmp\\TransAtomicCore.apk")
# find string usage
target = "filter by intentDefinition"
for cls in dx.get_classes():
    src = cls.name
    for meth in cls.get_methods():
        try:
            code = meth.get_method()
        except Exception:
            continue
        if code and code.get_bc():
            for ins in code.get_bc().get_instructions():
                op = ins.get_output()
                if target in op:
                    print("HIT", src, meth.name)
                    break
