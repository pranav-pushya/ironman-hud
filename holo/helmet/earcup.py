"""Recognize two visible index-finger taps at the wearer's right earcup."""
import numpy as np

from .tracking import intrinsics


class EarcupTaps:
    def __init__(self):
        self.previous_target = None
        self.last_sample = -float("inf")
        self.reset()

    def reset(self):
        self.outside_tip = None
        self.down = None
        self.first_release = None

    def _touch(self, distance, when, tip, span):
        # Distances are fractions of the projected, unturned ear-to-ear span.
        # Separate entry and release thresholds reject landmark jitter at the rim.
        if distance >= .205:
            self.outside_tip = tip
            if self.down is None:
                return False
            duration = when-self.down
            self.down = None
            if duration > .38:
                self.first_release = None
                return False
            if self.first_release is not None and .09 <= when-self.first_release <= .78:
                self.first_release = None
                return True
            self.first_release = when
        elif distance <= .145 and self.outside_tip is not None:
            # Moving one's head past a stationary fingertip is not a tap.
            if np.linalg.norm(tip-self.outside_tip) >= .040*span:
                self.down = when
            self.outside_tip = None
        return False

    def update(self, samples, pose, fit, width, height, now):
        if pose is None or now-pose.timestamp > .15:
            self.previous_target = None
            self.reset()
            return False
        ears = fit.ears(pose, width, height)
        focal = intrinsics(width,height)[0,0]
        span = focal * fit.ear_span / np.asarray(pose.matrix).reshape(4,4)[2,3]
        target = np.r_[ears.ravel(),span]
        previous = self.previous_target
        self.previous_target = (now,target)
        if (previous is None or not 0 < now-previous[0] <= .45
                or np.linalg.norm(target[:2]-previous[1][:2]) > .55*span):
            self.reset()
            previous = (now,target)

        fired = False
        for sample in samples:
            when = sample.timestamp
            if when <= self.last_sample:
                continue
            if when-self.last_sample > .30:
                self.reset()
            self.last_sample = when
            hand = sample.result
            if hand is None or hand.score < .55 or not -.06 <= now-when <= .45:
                self.reset()
                continue
            # The capture worker can deliver several fingertips during one HUD
            # frame. Interpolate the moving ear anchors at each capture time.
            if previous[0] == now:
                anchor = target
                if abs(now-when) > .12:
                    continue
            else:
                mix = np.clip((when-previous[0])/(now-previous[0]),0.,1.)
                anchor = previous[1]+mix*(target-previous[1])
            x,y = hand.lm[8]
            tip = np.array([(1.-x if sample.mirrored else x)*width,y*height])
            right = np.linalg.norm(tip-anchor[:2])
            left = np.linalg.norm(tip-anchor[2:4])
            if not np.isfinite(right) or (left < .21*anchor[4] and left <= right):
                self.reset()
                continue
            fired |= self._touch(right/anchor[4], when, tip, anchor[4])
        return fired
