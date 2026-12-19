package com.example.kharazmiadmin

import android.animation.ValueAnimator
import android.os.Build
import android.view.animation.DecelerateInterpolator
import android.widget.ViewFlipper

// Decorative feedback only: state and actions are already available, even mid-fade.
internal fun ViewFlipper.animateVisibleRegistrationStep() {
    for (index in 0 until childCount) {
        val step = getChildAt(index)
        step.animate().cancel()
        step.alpha = 1f
    }
    // API 24–25 have no equivalent preference API; default to no added motion there.
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O || !ValueAnimator.areAnimatorsEnabled()) return
    val step = currentView ?: return
    step.alpha = 0.75f
    step.animate()
        .alpha(1f)
        .setInterpolator(DecelerateInterpolator())
        .setDuration(AnimationConstants.ANIM_MICRO)
        .start()
}
