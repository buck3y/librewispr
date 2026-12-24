package sotto.android;

import android.app.Activity;
import android.os.Bundle;
import android.text.InputType;
import android.view.inputmethod.EditorInfo;
import android.widget.EditText;
import android.widget.LinearLayout;

/** Another app with text fields. In Java, because a test's app has no Kotlin library of its own. */
public class PadActivity extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout column = new LinearLayout(this);
        column.setOrientation(LinearLayout.VERTICAL);
        column.setPadding(40, 200, 40, 40);
        int text = InputType.TYPE_CLASS_TEXT;
        add(column, "note", text | InputType.TYPE_TEXT_FLAG_MULTI_LINE, 0);
        add(column, "search", text, EditorInfo.IME_ACTION_SEARCH);
        add(column, "secret", text | InputType.TYPE_TEXT_VARIATION_PASSWORD, 0);
        add(column, "pin", InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_VARIATION_PASSWORD, 0);
        add(column, "private", text, EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING);
        setContentView(column);
    }

    private void add(LinearLayout to, String name, int type, int options) {
        EditText field = new EditText(this);
        field.setId(name.hashCode() & 0xffffff);
        field.setContentDescription(name);
        field.setInputType(type);
        field.setImeOptions(options | EditorInfo.IME_FLAG_NO_EXTRACT_UI);
        field.setOnEditorActionListener((view, action, event) -> {
            if (action != EditorInfo.IME_ACTION_SEARCH) return false;
            field.setText("searched for " + field.getText());
            return true;
        });
        to.addView(field);
    }
}
