package ch.yarx.jasscardeye

import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.CenterAlignedTopAppBar
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp

// Android only.

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun SheetHeader(title: String, onDone: () -> Unit) {
    CenterAlignedTopAppBar(
        title = {
            Text(title, style = JassType.headline, maxLines = 1, overflow = TextOverflow.Ellipsis,
                modifier = Modifier.semantics { heading() })
        },
        actions = {
            TextButton(onClick = onDone) {
                Text(stringResource(R.string.common_done), style = JassType.headline, color = JassColors.Green)
            }
        },
        expandedHeight = 48.dp,
        windowInsets = WindowInsets(0),
        colors = TopAppBarDefaults.topAppBarColors(containerColor = Color.Transparent, titleContentColor = Color.White),
        modifier = Modifier.padding(horizontal = 12.dp),
    )
}
