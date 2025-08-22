# Ball Following Robot

A computer vision-based robotic system that detects and tracks a purple ping pong ball using a Fable robot with camera integration. The system uses OpenCV for ball detection, inverse kinematics for robot positioning, and real-time camera feed processing.

## Project Overview

This project implements a ball-following robot system that:
- Detects purple ping pong balls in real-time using computer vision
- Calculates 3D ball position using camera calibration data
- Uses inverse kinematics to position the robot's laser pointer at the ball
- Provides real-time visualization and tracking capabilities
- Includes camera calibration tools for accurate measurements

## Installation and Setup

### Prerequisites
This project uses [uv](https://github.com/astral-sh/uv) for fast Python package management. uv provides faster dependency resolution and installation compared to pip.

### Installing uv
```bash
# On macOS with Homebrew
brew install uv

# On macOS/Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# On Windows
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

### Project Setup
1. Clone the repository and navigate to the project directory
2. Sync dependencies using uv:
   ```bash
   uv sync
   ```
   This command reads `pyproject.toml` and installs all dependencies specified, including the local `fableapi` package from the `additions/` directory.

### Running Files with uv
Execute Python files using uv's virtual environment:
```bash
# Run the main ball following program
uv run main.py

# Run other scripts
uv run calibrate_camera.py
uv run get_calibration_data.py
uv run detect_ball.py
```

## File Structure and Functionality

### Core Python Files

#### `main.py`
The main entry point for the ball following system. Initializes the Fable robot with camera support and runs the main detection loop:
- Creates a Fable instance with robot and camera connections
- Continuously detects ball position using computer vision
- Commands the robot's laser to point at detected balls
- Displays real-time camera feed with ball detection overlay

#### `fable.py`
Core robot control class that integrates all system components:
- **Robot Control**: Motor angle setting/getting, battery monitoring
- **Computer Vision**: Ball detection and coordinate transformation
- **Kinematics**: Forward/inverse kinematics using URDF model and ikpy
- **Coordinate Systems**: Converts between camera, robot, and global coordinates
- **Data Management**: Stores ball position history, angle history, and time stamps
- **Filtering**: Implements Z-coordinate outlier detection for stable distance measurements
- **Visualization**: 3D plotting of ball trajectories and error/velocity analysis

Key methods:
- `detectBall()`: Main detection pipeline returning global coordinates
- `setLaserPosition()`: Positions robot laser at target coordinates
- `inverseKinematics()`: Calculates joint angles for target positions
- `camera_to_global_coordinates()`: Transforms camera coordinates to robot base frame

#### `detect_ball.py`
Computer vision module for ball detection and camera calibration:
- **Ball Detection**: Two detection methods (LAB and HSV color spaces)
- **Color Segmentation**: Configurable thresholds for purple ball detection
- **Shape Validation**: Circularity and area filtering to ensure detected objects are balls
- **Camera Calibration**: Pre-calibrated camera matrix and distortion coefficients
- **Coordinate Normalization**: Undistorts pixel coordinates using camera parameters

Functions:
- `locateV2()`: Robust ball detection with morphological operations
- `normalized_coordinates()`: Converts pixel coordinates to normalized camera coordinates
- `create_seg_sliders()`: Interactive color threshold adjustment

#### `calibrate_camera.py`
Camera calibration processor that:
- Processes chessboard calibration images from `callibration_pictures/` directory
- Calculates camera intrinsic parameters (focal length, optical center)
- Computes distortion coefficients for image correction
- Provides per-image reprojection error analysis
- Outputs camera matrix and distortion coefficients for use in `detect_ball.py`

#### `get_calibration_data.py`
Interactive calibration data collection tool:
- Captures live camera feed for chessboard detection
- Automatically saves calibration frames when chessboard is detected
- Uses 6x9 chessboard pattern with configurable square size (87mm default)
- Saves images to `callibration_pictures/` directory for processing

## Dependencies

The project uses the following key dependencies (managed in `pyproject.toml`):

- **OpenCV** (`opencv-python`): Computer vision and image processing
- **NumPy** (`numpy<2.0`): Numerical computations and array operations  
- **Robotics Toolbox** (`roboticstoolbox-python==1.0.3`): Robot kinematics and dynamics
- **ikpy**: Inverse kinematics calculations
- **Matplotlib**: Data visualization and plotting
- **SciPy** (`scipy<1.9.0`): Scientific computing functions
- **FableAPI**: Custom robot control interface (local package in `additions/`)
- **Jupyter**: Interactive development environment
- **PySerial**: Serial communication with robot hardware

## Usage

### Basic Ball Following
```bash
uv run main.py
```
This starts the main ball following loop. Ensure:
- Camera is connected (default camera index 0)
- Purple ping pong ball is visible in camera view
- Press 'q' to quit the application

### Camera Calibration Workflow
1. **Collect Calibration Data**:
   ```bash
   uv run get_calibration_data.py
   ```
   - Place 6x9 chessboard in camera view
   - Script automatically captures frames when pattern is detected
   - Press ESC to exit when sufficient frames are collected

2. **Process Calibration**:
   ```bash
   uv run calibrate_camera.py
   ```
   - Processes images from `callibration_pictures/` directory
   - Outputs camera matrix and distortion coefficients
   - Update values in `detect_ball.py` for accurate measurements


## Configuration

### Robot Settings
- Modify robot connection parameters in `main.py` and `fable.py`
- Adjust camera index based on your hardware setup
- Update URDF file path if using different robot configuration

### Detection Parameters
- Ball color thresholds in `detect_ball.py` (HSV/LAB ranges)
- Minimum/maximum ball area and circularity thresholds
- Camera calibration parameters (camera matrix, distortion coefficients)

### Calibration Settings
- Chessboard dimensions in calibration scripts (default: 6x9)
- Square size in millimeters (default: 87mm)
- Camera index for calibration data collection