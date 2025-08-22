from fable import Fable
import cv2

fable = Fable(robot_connected=False, camera_connected=True, camera_index=0)

while True:
    coords, frame_coords, frame = fable.detectBall()

    if coords and frame_coords:
        fable.setLaserPosition([coords[0], coords[1], coords[2]])

    fable.showFrame(frame)

    # Close and save weights
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break
