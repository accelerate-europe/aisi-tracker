"""State-first record heads and the browser gate's independent failure cases."""


import pytest

from scripts import check_page


def test_phone_panel_identity_uses_base_names_for_same_named_institutes():
    from test_check_page import _names_data

    data = _names_data()
    data['dataset'] = {'vocabularies': {'function': {}}}
    for state in data['jurisdictions']:
        state['status'] = 'established' if state['id'] == 'GB' else 'planned'
    rows = {row['id']: row for row in check_page.function_phone_model(data)['rows']}
    assert rows['gb-aisi']['head_name'] == 'United Kingdom, AI Security Institute'
    assert rows['es-isia']['head_name'] == 'Spain, AI Security Institute'
    # Standalone Institute fields still disambiguate the same base name with the state suffix.
    assert check_page.expected_display_names(data)['gb-aisi'] == 'AI Security Institute (United Kingdom)'
    assert check_page.expected_display_names(data)['es-isia'] == 'AI Security Institute (Spain)'


@pytest.mark.parametrize('replacement', ['AI Security Institute (Spain)', 'AI Security Institute (Spain), Spain', 'Spain, Spain AISI'])
def test_funding_content_requires_state_before_full_recorded_name(replacement):
    from test_check_page import _names_data, _names_html

    html = _names_html().replace('>Spain, AI Security Institute</span>', '>' + replacement + '</span>')
    assert any('in full' in e for e in check_page.check_institute_names(html, _names_data()))


def test_funding_content_keeps_the_visually_hidden_separator():
    from test_check_page import _names_data, _names_html

    html = _names_html().replace('>Spain, AI Security Institute</span>',
                                '><span class="head-state">Spain</span><span class="head-separator vh">, </span>'
                                '<span class="head-institute">AI Security Institute</span></span>')
    assert check_page.check_institute_names(html, _names_data()) == []
