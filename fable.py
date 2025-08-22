import os
import time
import numpy as np
from FableAPI.fable_init import api
from detect_ball import (
    locateV2,
    normalized_coordinates,
    camera_matrix,
)
import cv2
import matplotlib.pyplot as plt
from ikpy.chain import Chain
from spatialmath import SE3


class Fable:
    def __init__(
        self, robot_id, robot_connected=True, camera_connected=True, camera_index=1
    ):
        ## Fable API
        self.api = api
        self.robot_connected = robot_connected
        if robot_connected:
            self.api.setup(blocking=True)
            moduleids = self.api.discoverModules()
            for m in moduleids:
                if robot_id is None:
                    exit()
                elif m.strip() == robot_id:
                    self.module = m
                    break
            if self.module is None:
                print("Module not found found")
                exit()
            self.getMotorAngles()
            print("Battery: ", self.getBattery())

        ## Camera
        self.camera_connected = camera_connected
        if camera_connected:
            self.camera = cv2.VideoCapture(camera_index)
            if not self.camera.isOpened():
                print("Cannot open camera")
                exit()

        ## IKPY setup
        # For some reason the base is seen as a joint and has to be disabled.
        # That is why there are 4 values in the active_links_mask
        self.robot = Chain.from_urdf_file(
            "fable.urdf", active_links_mask=[False, True, True, True]
        )

        ## Storage
        self.ball_history = []
        self.angle_history = []
        self.time_history = []

        # Add filter for Z values
        self.z_history = []
        self.z_filter_size = (
            10  # Number of previous values to keep for outlier detection
        )
        self.z_outlier_threshold = 2.0  # Standard deviations for outlier detection

    def setMotorAngles(self, tau_1, tau_2):
        """
        Set the motor angles (in radians) of the fable robot
        """
        if not self.robot_connected:
            return

        api.setPos(tau_1, tau_2, self.module)

    def getMotorAngles(self):
        """
        Returns the current motor angles in radians
        """
        if not self.robot_connected:
            return None

        angle0 = np.deg2rad(self.api.getPos(0, self.module))
        angle1 = np.deg2rad(self.api.getPos(1, self.module))

        self.angles = angle0, angle1

        return angle0, angle1

    def setLaserPosition(self, position):
        """
        Set the laser position in global coordinates
        """
        if not self.robot_connected:
            return

        # Calculate the angles to reach the position
        angles = self.inverseKinematics(position)

        # Store the angles
        self.angle_history.append(angles)

        # Set the motor angles
        self.setMotorAngles(np.rad2deg(angles[0]), np.rad2deg(angles[1]))

    def inverseKinematics(self, point):
        """
        Returns the angles in radians and length of prismatic joint in cm
        [angle0, angle1, length]
        """
        # Use the previous angles as the initial position
        if len(self.angle_history) == 0:
            previous_angles = [0, 0, 0, 0]
        else:
            previous_angles = self.angle_history[-1]

        # Inverse kinematics
        sol = self.robot.inverse_kinematics(
            point,
            initial_position=[
                0,
                previous_angles[0],
                previous_angles[1],
                previous_angles[2],
            ],
        )
        sol = sol[1:]
        return sol

    def forwardKinematics(self, angles):
        """
        Returns the forward kinematics of the fable robot
        """
        angles = [0, angles[0], angles[1], angles[2]]
        homotrans = self.robot.forward_kinematics(angles)
        return SE3(homotrans)

    def ball_to_camera_coordinates(self, x_norm, y_norm, radius):
        """
        Convert normalized ball pixel coordinates to camera coordinate frame.
        """

        if radius > 0:
            real_radius = 20  # TODO: Change this to the real radius of the ball
            f = camera_matrix[0, 0]  # TODO: Run calibration to get the camera matrix
            Z = f * real_radius / radius
            Z = Z / 10  # Convert to cm

            # Apply outlier detection and filtering to Z
            Z_filtered = self._filter_z_outlier(Z)

            cam_x = x_norm * Z_filtered
            cam_y = y_norm * Z_filtered

            return cam_x, cam_y, Z_filtered
        else:
            raise ValueError("Invalid radius: must be greater than 0")

    def camera_to_global_coordinates(self, X, Y, Z):
        """
        Convert camera coordinates to robot base coordinates.
        T_cam_ee : extrinsic transform from end-effector to camera (default identity if aligned)
        """
        # Camera is 2cm above the end-effector, 4.5cm in front of the end-effector
        # TODO: Adjust these values to the real position of the camera, and adjust
        # the rotation to the real orientation of the camera.
        T_cam_ee = SE3(2, 0, 4.5) * SE3.RPY(0, 0, np.deg2rad(180))

        # Point in camera frame
        p_cam = SE3(X, Y, Z)

        # Get latest angles
        self.getMotorAngles()

        # End-effector pose in global frame
        T_world_ee = self.forwardKinematics([self.angles[0], self.angles[1], 0])

        # Transform point to global frame
        p_global = T_world_ee * T_cam_ee * p_cam
        return p_global.t[:3]

    def positional_error(self, target_position):
        """
        Calculate the positional error between the target position and the same
        position projected orthogonally onto the camera centerline.
        """
        current_angles = self.getMotorAngles()
        current_position = self.forwardKinematics(
            [current_angles[0], current_angles[1], 0]
        )

        # Extract the 4x4 transformation matrix from SE3 object
        transform_matrix = (
            current_position.A
        )  # or current_position.data[0] depending on spatialmath version

        # Extract camera position from homogeneous transformation matrix
        camera_pos = transform_matrix[:3, 3]  # Extract translation (x, y, z)

        # Extract camera direction (assuming it's the Z-axis of the camera frame)
        camera_direction = transform_matrix[:3, 2]  # Z-axis direction

        # Convert target_position to numpy array if it isn't already
        ball_pos = np.array(target_position)

        # Calculate vector from camera to ball
        camera_to_ball = ball_pos - camera_pos

        # Project onto camera centerline
        # t = dot product of (ball - camera) with camera direction
        t = np.dot(camera_to_ball, camera_direction)

        # Find closest point on camera centerline
        closest_point_on_centerline = camera_pos + t * camera_direction

        # Calculate perpendicular error vector
        error_vector = ball_pos - closest_point_on_centerline

        return error_vector

    def angle_error(self, target_position):
        """
        Calculate difference between the robots current
        angles and the angles necessary to hit the target position
        Returns [error_angle1, error_angle2]
        """
        current_angles = self.getMotorAngles()
        target_angles = self.inverseKinematics(target_position)[:2]
        return [
            target_angles[0] - current_angles[0],
            target_angles[1] - current_angles[1],
        ]

    def calculate_velocities(self):
        """
        Calculate the velocity of the ball in the robot base coordinate frame.
        Velocity is based on the change in position between the last two positions.
        """
        if len(self.ball_history) < 2 or len(self.time_history) < 2:
            return None

        # Get the last two positions and times
        pos1 = np.array(self.ball_history[-2])
        pos2 = np.array(self.ball_history[-1])
        t1 = self.time_history[-2]
        t2 = self.time_history[-1]

        # Calculate velocity (position change per unit time)
        dt = t2 - t1
        if dt == 0:
            return None  # Avoid division by zero
        velocity = (pos2 - pos1) / dt
        return velocity

    def getBattery(self):
        """
        Returns the battery level of the robot
        """
        if not self.robot_connected:
            return None
        return self.api.getBattery(self.module)

    def showFrame(self, frame):
        """
        Show a OpenCV window with the frame
        """
        if not self.camera_connected or frame is None:
            return
        cv2.imshow("Camera", frame)

    def detectBall(self):
        """
        Detect the ball in the frame and return the global coordinates of the ball.
        Returns:
            - (global_x, global_y, global_z): The global coordinates of the ball
            - (x_norm, y_norm): The normalized coordinates of the ball in the frame
            - frame: The frame from the camera
        """
        try:
            if not self.camera_connected:
                return

            # Read frame
            ret, frame = self.camera.read()

            if not ret:
                return None, None

            # Detect the ball in the frame, and get the coordinates and radius
            x, y, r = locateV2(frame, hsv=True)

            # Undistort and normalize the coordinates
            x_norm, y_norm = normalized_coordinates(x, y)

            # Convert the coordinates to camera coordinates
            camera_x, camera_y, camera_z = self.ball_to_camera_coordinates(
                x_norm, y_norm, r
            )

            # Convert the coordinates to global coordinates
            global_x, global_y, global_z = self.camera_to_global_coordinates(
                camera_x, camera_y, camera_z
            )

            # Store the ball history and time
            self.ball_history.append((global_x, global_y, global_z))
            self.time_history.append(time.time())

            return (global_x, global_y, global_z), (x_norm, y_norm), frame

        except Exception as e:
            print(e)
            return None, None, frame

    def _filter_z_outlier(self, new_z):
        """
        Filters outliers using statistical methods. This is necessary since the ball radius can be unreliable.
        """
        if len(self.z_history) == 0:
            # First measurement, just add it
            self.z_history.append(new_z)
            return new_z

        # Add new measurement
        self.z_history.append(new_z)

        # Keep only the last N measurements
        if len(self.z_history) > self.z_filter_size:
            self.z_history.pop(0)

        # Calculate statistics
        z_array = np.array(self.z_history)
        z_mean = np.mean(z_array)
        z_std = np.std(z_array)

        # Check if new value is an outlier
        if z_std > 0:  # Avoid division by zero
            z_score = abs(new_z - z_mean) / z_std

            if z_score > self.z_outlier_threshold:
                # Value is an outlier, use median of recent values instead
                z_filtered = np.median(z_array[:-1])  # Exclude the outlier
                print(
                    f"Z outlier detected: {new_z:.2f} (z-score: {z_score:.2f}), using filtered value: {z_filtered:.2f}"
                )
            else:
                # Value is not an outlier, use it
                z_filtered = new_z
        else:
            # No variation in data, use new value
            z_filtered = new_z

        return z_filtered

    def plot_error_velocity_history(self, error):
        """
        Plot the error and velocity history of the ball in 3D space
        """
        if not self.ball_history or len(self.ball_history) < 2:
            print("No velocity to plot")
            return

        if error is None:
            print("No error to plot")
            return

        # Convert list of tuples to numpy array for indexing
        ball_history_array = np.array(self.ball_history)

        # Calculate velocities using np.diff (this reduces size by 1)
        velocities = np.diff(ball_history_array, axis=0)  # Shape: (n-1, 3)

        # Create 3 Plots
        fig, axs = plt.subplots(4, 1, figsize=(10, 15), sharex=True)

        # Plot X velocity
        axs[0].plot(velocities[:, 0], label="Velocity X")
        axs[0].set_ylabel("Velocity X (cm/s)")
        axs[0].set_title("Velocity in X Direction Over Time")
        axs[0].legend()

        # Add secondary y-axis for error on the right
        ax_error_x = axs[0].twinx()
        ax_error_x.plot(error[:], label="Error", color="red")
        ax_error_x.set_ylabel("Error", color="red")
        ax_error_x.tick_params(axis="y", labelcolor="red")

        # Plot Y velocity
        axs[1].plot(velocities[:, 1], label="Velocity Y", color="orange")
        axs[1].set_ylabel("Velocity Y (cm/s)")
        axs[1].set_title("Velocity in Y Direction Over Time")
        axs[1].legend()

        # Add secondary y-axis for error on the right
        ax_error_y = axs[1].twinx()
        ax_error_y.plot(error[:], label="Error", color="red")
        ax_error_y.set_ylabel("Error", color="red")
        ax_error_y.tick_params(axis="y", labelcolor="red")

        # Plot Z velocity
        axs[2].plot(velocities[:, 2], label="Velocity Z", color="green")
        axs[2].set_ylabel("Velocity Z (cm/s)")
        axs[2].set_xlabel("Time Step")
        axs[2].set_title("Velocity in Z Direction Over Time")
        axs[2].legend()

        # Add secondary y-axis for error on the right
        ax_error_z = axs[2].twinx()
        ax_error_z.plot(error[:], label="Error", color="red")
        ax_error_z.set_ylabel("Error", color="red")
        ax_error_z.tick_params(axis="y", labelcolor="red")

        # Plot magnitude of velocity
        velocity_magnitude = np.linalg.norm(velocities, axis=1)
        axs[3].plot(velocity_magnitude, label="Velocity Magnitude")
        axs[3].set_ylabel("Velocity Magnitude (cm/s)")
        axs[3].set_title("Velocity Magnitude Over Time")
        axs[3].legend()

        # Add secondary y-axis for error on the right
        ax_error_v = axs[3].twinx()
        ax_error_v.plot(error[:], label="Error", color="red")
        ax_error_v.set_ylabel("Error", color="red")
        ax_error_v.tick_params(axis="y", labelcolor="red")

        # Save the plot in folder plots
        os.makedirs("plots", exist_ok=True)
        plt.savefig(f"plots/error_history.png")
        print(f"Saved plot to plots/error_history.png")
        plt.tight_layout()
        plt.show()

    def plot_ball_history(self):
        """
        Make a 3D plot of the ball history with temporal coloring
        """
        # Get the ball history
        ball_history = self.ball_history

        # Convert list of tuples to numpy array for indexing
        if ball_history:
            ball_history_array = np.array(ball_history)
            num_points = len(ball_history_array)

            # Plot the ball history
            fig = plt.figure()
            ax = fig.add_subplot(111, projection="3d")

            # Create color gradient from blue (early) to red (late)
            colors = plt.cm.coolwarm(np.linspace(0, 1, num_points))

            # Plot all points except the last one with temporal coloring
            if num_points > 1:
                ax.scatter(
                    ball_history_array[:-1, 0],
                    ball_history_array[:-1, 1],
                    ball_history_array[:-1, 2],
                    c=colors[:-1],
                    s=50,  # size of regular points
                    alpha=0.7,
                )

            # Plot the last point with different marker and size to make it stand out
            ax.scatter(
                ball_history_array[-1, 0],
                ball_history_array[-1, 1],
                ball_history_array[-1, 2],
                c="red",
                s=200,  # larger size
                marker="*",  # star marker
                edgecolors="black",
                linewidth=2,
                alpha=1.0,
            )

            # Set labels and title
            ax.set_xlabel("X")
            ax.set_ylabel("Y")
            ax.set_zlabel("Z")
            ax.set_title("Ball Position History (Temporal Progression)")

            # Get the current data ranges
            x_range = ball_history_array[:, 0].max() - ball_history_array[:, 0].min()
            y_range = ball_history_array[:, 1].max() - ball_history_array[:, 1].min()
            z_range = ball_history_array[:, 2].max() - ball_history_array[:, 2].min()

            # Find the maximum range to make all axes equal
            max_range = max(x_range, y_range, z_range)

            # Calculate centers for each axis
            x_center = (
                ball_history_array[:, 0].max() + ball_history_array[:, 0].min()
            ) / 2
            y_center = (
                ball_history_array[:, 1].max() + ball_history_array[:, 1].min()
            ) / 2
            z_center = (
                ball_history_array[:, 2].max() + ball_history_array[:, 2].min()
            ) / 2

            # Set equal limits for all axes
            ax.set_xlim(x_center - max_range / 2, x_center + max_range / 2)
            ax.set_ylim(y_center - max_range / 2, y_center + max_range / 2)
            ax.set_zlim(z_center - max_range / 2, z_center + max_range / 2)

            # Add a colorbar to show temporal progression
            sm = plt.cm.ScalarMappable(
                cmap=plt.cm.coolwarm, norm=plt.Normalize(0, num_points - 1)
            )
            sm.set_array([])
            cbar = plt.colorbar(sm, ax=ax, shrink=0.5, aspect=20)
            cbar.set_label("Time Step")

            plt.show()
        else:
            print("No ball history to plot")
