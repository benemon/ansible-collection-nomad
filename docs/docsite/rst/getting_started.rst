.. _ansible_collections.benemon.nomad.docsite.getting_started:

Getting started
===============

The :anscollection:`benemon.nomad` collection manages HashiCorp Nomad and Nomad
Enterprise over the HTTP API, through the `nomadpy <https://pypi.org/project/nomadpy/>`_
client. Every plugin runs on the controller or on a delegated host that can
reach the API.

Before you start
----------------

You need:

- ansible-core 2.19 or newer, on Python 3.11 or newer.
- A Nomad cluster whose HTTP API the controller can reach.
- A management token, when the cluster has ACLs enabled. This page creates a
  namespace, and the
  `namespaces API <https://developer.hashicorp.com/nomad/api-docs/namespaces>`_
  requires a management token to write one.

Install
-------

1. Install the collection:

   .. code-block:: console

      ansible-galaxy collection install benemon.nomad

2. Install nomadpy with its ``exec`` extra, at the version the collection's
   ``requirements.txt`` names:

   .. code-block:: console

      pip install -r ~/.ansible/collections/ansible_collections/benemon/nomad/requirements.txt

Run your first task
-------------------

1. Set the address of the cluster and your token in the environment. The
   plugins read the same variables as the Nomad CLI:

   .. code-block:: console

      export NOMAD_ADDR=https://nomad.example.com:4646
      export NOMAD_TOKEN=<secret ID of your token>

2. Save this play as ``namespace.yml``:

   .. code-block:: yaml

      - hosts: localhost
        gather_facts: false
        tasks:
          - name: Create the web namespace
            benemon.nomad.nomad_namespace:
              name: web
              description: Web tier

3. Run the play:

   .. code-block:: console

      ansible-playbook namespace.yml

   The task reports ``changed``.

Check
-----

1. Run the play again. The task reports ``ok``, because the namespace on the
   server already matches the task.

2. Add ``state: absent`` to the task and run the play to remove the namespace.
   The task reports ``changed``.

Next steps
----------

- :ref:`ansible_collections.benemon.nomad.docsite.reference` lists the
  connection options and how the modules behave.
- :ref:`ansible_collections.benemon.nomad.docsite.jobs` covers registering,
  waiting for and stopping jobs.
- :ref:`ansible_collections.benemon.nomad.docsite.secrets` states where
  variable items and ACL token secrets appear in a play's output.
- :ref:`ansible_collections.benemon.nomad.docsite.inventory` builds an
  inventory from a cluster.
- :ref:`ansible_collections.benemon.nomad.docsite.exec` runs tasks inside
  allocations.
- :ref:`ansible_collections.benemon.nomad.docsite.examples` shows complete
  playbooks.
