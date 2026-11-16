"""从 train_transfer_ride.png 精确裁出 AI Suggestions 小部件区域 (546,189,1032,717)。"""
from PIL import Image
im=Image.open(r"D:\Users\admin\AppData\Roaming\phone-remote\cards\train_transfer_ride.png")
crop=im.crop((546,189,1032,717))
crop.save(r"D:\代码\phone-remote\_tmp_ai_widget.png")
print("裁出 AI Suggestions 小部件 -> _tmp_ai_widget.png", crop.size)
# 也放大 2x 方便看
big=crop.resize((crop.width*2, crop.height*2))
big.save(r"D:\代码\phone-remote\_tmp_ai_widget_2x.png")
print("放大2x -> _tmp_ai_widget_2x.png", big.size)
