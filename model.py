from ultralytics import YOLO

# Load the pre-trained YOLOv8 model (e.g., yolov8n.pt)
model = YOLO('yolov8n.pt')  # Use 'yolov8n.pt' for faster but less accurate training

# Specify the path to your data.yaml file
data_yaml = 'Vehicle_Detection_Image_Dataset/data.yaml'

# Train the model using the dataset with adjusted parameters for CPU usage
model.train(data=data_yaml, 
            epochs=20,       # Reduce epochs to speed up training on CPU
            imgsz=416,       # Smaller image size (e.g., 416 or 320) to reduce memory usage
            batch=4,         # Reduce batch size to fit the CPU memory
            device='cpu',    # Explicitly specify CPU usage
            save=True, 
            save_dir='runs/train/exp')
